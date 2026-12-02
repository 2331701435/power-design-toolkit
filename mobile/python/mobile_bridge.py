"""Offline, JSON-only adapter to the existing engineering kernels.

Run this in one worker, never concurrently. It starts no Qt or HTTP server and
never executes arbitrary code. User files live under MOBILE_FS_ROOT (/mobilefs).
The desktop kernels remain the authority for model domains and loss provenance.
"""
from __future__ import annotations

import base64
from contextlib import contextmanager, redirect_stdout, redirect_stderr
from dataclasses import fields, is_dataclass
from enum import Enum
import importlib
import io
import json
import math
import mimetypes
import os
from pathlib import Path
import sys
import tempfile
import time

from mobile_transport import annotate_numbers, restore_numbers, project_request_from_text

SCHEMA_VERSION = 1
MAX_INPUT_BYTES = 8 * 1024 * 1024
MAX_FILE_BYTES = 32 * 1024 * 1024
_BUSY = False

CLI_MODULES = {
    'llc-design': 'llc_design.__main__',
    'pfc-design': 'pfc_design.__main__',
    'pfc-control-lab': 'pfc_design.control_cli',
    'vienna-control-lab': 'pfc_design.vienna_cli',
    'power-control-tools': 'power_control_tools.__main__',
    'power-control-codegen': 'power_codegen.cli',
}
CLI_COMMANDS = {
    'llc-design': ['run', 'waveforms', 'model-compare', 'small-signal', 'digital-loop',
                   'transformer-design', 'optimize', 'write-template', 'devices', 'cores',
                   'materials', 'v8-sr', 'v8-dcm', 'interleaved', 'v8-magnetics', 'closed-loop-selftest'],
    'pfc-design': ['run', 'optimize', 'map', 'diodes', 'totem', 'cores', 'mosfets', 'version'],
    'pfc-control-lab': [], 'vienna-control-lab': [],
    'power-control-tools': ['s2z', 'filter'],
    'power-control-codegen': ['ttpl', 'vienna', 'llc'],
    'power-stage-design': ['PROJECT --report OUTPUT.html'],
}

LLC_DEFAULTS = {'ambient_temperature_c': 45.0, 'bus_capacitance_f': 0.0018, 'efficiency_assumption': 0.96, 'ln_ratio': 5.0, 'maximum_frequency_hz': 180000.0, 'minimum_frequency_hz': 60000.0, 'output_cap_esr_ohm': 0.0015, 'output_capacitance_f': 0.0015, 'parameter_mode': 'AUTO_DESIGN', 'pout_w': 3000.0, 'primary_deadtime_s': 2e-07, 'primary_device': 'REF_650V_SIC_45M', 'primary_junction_temperature_c': 100.0, 'primary_parallel_devices': 1, 'primary_topology': 'FULL_BRIDGE', 'primary_turns': 30, 'primary_zvs_margin_required': 1.2, 'q_full_load': 0.35, 'rectifier_equivalent_drop_v': 0.4, 'requested_hold_time_s': 0.02, 'resonant_frequency_hz': 100000.0, 'secondary_turns': 4, 'sr_device': 'REF_100V_SI_1P8M', 'sr_junction_temperature_c': 100.0, 'sr_parallel_devices_per_position': 2, 'vbus_hold_end_v': 300.0, 'vbus_max_v': 420.0, 'vbus_min_normal_v': 360.0, 'vbus_nom_v': 400.0, 'vout_v': 53.0, 'winding_temperature_c': 100.0}
DAB_DEFAULTS = {'va_v': 400.0, 'vb_cases_v': (400.0,), 'load_ratios': (0.5,), 'turns_ratio': 1.0, 'switching_hz': 80000.0, 'inductance_h': 3e-05, 'primary_capacitance_f': 4.7e-06, 'output_capacitance_f': 0.001, 'series_resistance_ohm': 0.02, 'low_power_w': 5000.0, 'rated_power_w': 7000.0, 'derate_end_v': 350.0, 'rated_start_v': 400.0, 'p_limit': 0.995, 'wave_samples': 1024, 'tbclk_hz': 100000000.0}
TTPL_DEFAULTS = {'vin_min_rms_v': 176.0, 'vin_nom_rms_v': 230.0, 'vin_max_rms_v': 264.0, 'line_frequency_hz': 50.0, 'bus_voltage_v': 400.0, 'output_power_w': 3300.0, 'efficiency': 0.97, 'switching_frequency_hz': 65000.0, 'inductor_ripple_ratio_peak': 0.3, 'bus_ripple_pp_v': 12.0, 'hold_up_time_s': 0.01, 'hold_up_end_voltage_v': 320.0, 'duty_min': 0.01, 'duty_max': 0.98, 'minimum_effective_pulse_s': 0.0, 'trace_points': 721}

LIMITATIONS = [
    'Engineering model results are not measurements or hardware validation.',
    'Native ngspice executables/shared libraries and host gcc compile/run verification are unavailable in the mobile runtime.',
    'C99 text/netlist generation does not establish compiled or circuit-simulation verification.',
    'Desktop Qt windows, external instrument connections, network services and MCP are not mobile calculation actions.',
    'Each solver retains its existing operating-domain restrictions; missing loss terms remain UNKNOWN.',
]


class UnsupportedOperation(ValueError):
    pass


def root_path() -> Path:
    return Path(os.environ.get('MOBILE_FS_ROOT', '/mobilefs')).resolve()


def source_path() -> Path:
    here = Path(__file__).resolve().parent
    for candidate in (here, *here.parents):
        if (candidate / 'power_stage_design').is_dir():
            return candidate
    raise RuntimeError('Bundled toolkit source directory is missing')


def user_path(value: str | Path, *, create_parent=False) -> Path:
    if not isinstance(value, (str, Path)) or not str(value) or '\x00' in str(value):
        raise ValueError('A nonempty relative user-file path is required')
    root = root_path()
    path = Path(value)
    resolved = (root / path).resolve() if not path.is_absolute() else path.resolve()
    if resolved == root or root not in resolved.parents:
        raise ValueError('User file paths must stay inside /mobilefs')
    if create_parent:
        resolved.parent.mkdir(parents=True, exist_ok=True)
    return resolved


def _relative(path: Path) -> str:
    return str(path.resolve().relative_to(root_path()))


def _files() -> list[dict]:
    root = root_path()
    if not root.exists():
        return []
    result = []
    for p in sorted(root.rglob('*')):
        if p.is_file() and not p.is_symlink() and not any(part.startswith('.') for part in p.relative_to(root).parts):
            if root in p.resolve().parents:
                result.append({'path': _relative(p), 'size': p.stat().st_size,
                               'mime': mimetypes.guess_type(p.name)[0] or 'application/octet-stream'})
    return result


def json_safe(value, notices=None):
    """Preserve finite numbers and UNKNOWN=None; no stringified opaque objects."""
    notices = [] if notices is None else notices
    if value is None or isinstance(value, (str, bool, int)):
        return value
    if isinstance(value, Enum):
        return json_safe(value.value, notices)
    if isinstance(value, float):
        if math.isfinite(value):
            return value
        notice = 'Non-finite numerical results are represented as null; they are not zero or a PASS.'
        if notice not in notices:
            notices.append(notice)
        return None
    if isinstance(value, complex):
        return {'real': json_safe(value.real, notices), 'imag': json_safe(value.imag, notices)}
    if isinstance(value, Path):
        return _relative(value) if root_path() in value.resolve().parents else str(value)
    if isinstance(value, dict):
        return {str(k): json_safe(v, notices) for k, v in value.items()}
    if isinstance(value, (tuple, list, set, frozenset)):
        return [json_safe(v, notices) for v in value]
    if is_dataclass(value) and not isinstance(value, type):
        return {f.name: json_safe(getattr(value, f.name), notices) for f in fields(value)}
    # NumPy is loaded lazily with the relevant calculation, not by the catalog.
    if type(value).__module__.startswith('numpy'):
        return json_safe(value.tolist() if hasattr(value, 'tolist') else value.item(), notices)
    if hasattr(value, 'model_dump'):
        return json_safe(value.model_dump(), notices)
    raise TypeError(f'Cannot export unsupported result type {type(value).__name__}')


def _input(value, depth=0):
    if depth > 40:
        raise ValueError('Request nesting is too deep')
    if isinstance(value, float) and not math.isfinite(value):
        raise ValueError('Request numbers must be finite')
    if isinstance(value, dict):
        if any(not isinstance(k, str) for k in value):
            raise ValueError('Request keys must be strings')
        for v in value.values():
            _input(v, depth + 1)
    elif isinstance(value, list):
        for v in value:
            _input(v, depth + 1)
    elif value is not None and not isinstance(value, (str, bool, int, float)):
        raise ValueError('Request must contain only JSON values')


def _example(id, title, request):
    return {'id': id, 'title': title, 'request': request}


def _project_examples():
    names = ['buck-loop', 'buck', 'boost', 'flyback', 'synchronous-buck-synthetic',
             'synchronous-buck-datasheet', 'four-switch-buck', 'four-switch-boost',
             'four-switch-unity', 'active-clamp-flyback', 'psfb-finite-coss',
             'qr-delayed-valley', 'two-switch-floating-nodes', 'half-bridge-dcm-suggestion',
             'push-pull-joint-ccm-suggestion', 'psfb-magnetizing-suggestion']
    result = []
    for name in names:
        p = source_path() / 'examples' / 'power_stage_design' / f'{name}.json'
        if p.is_file():
            result.append(_example('psd-' + name, name,
                                  {'action': 'powerstage.calculate', 'project': json.loads(p.read_text()), 'sample_count': 512}))
    base = {'vin_v': 48.0, 'vout_v': 5.0, 'iout_a': 2.0, 'fsw_hz': 100000.0,
            'inductance_h': 470e-6, 'capacitance_f': 1e-3, 'turns_ratio_np_ns': 2.0,
            'secondary_inductance_h': 100e-6, 'transfer_capacitance_f': 1e-3,
            'magnetizing_inductance_h': 1e-3, 'diode_drop_v': 0.0}
    for topology in ['T03', 'T05', 'T06', 'T07', 'T08', 'T10', 'T12', 'T13', 'T14', 'T15', 'T16', 'T17']:
        result.append(_example('psd-' + topology, topology + ' · 理想周期参考',
                               {'action': 'powerstage.calculate', 'inputs': {**base, 'topology': topology}}))
    result.append(_example('psd-T04', 'T04 Fly-Buck', {'action': 'powerstage.calculate', 'inputs': {
        'topology': 'T04', 'vin_v': 24, 'vout_v': 5, 'iout_a': .2, 'fsw_hz': 100000,
        'inductance_h': 47e-6, 'capacitance_f': 100e-6, 'turns_ratio_np_ns': 1,
        'diode_drop_v': .4, 'leakage_inductance_h': 1e-6, 'primary_capacitance_f': 47e-6,
        'primary_output_current_a': .1}}))
    result.append(_example('psd-T19', 'T19 Series Capacitor Buck', {'action': 'powerstage.calculate', 'inputs': {
        'topology': 'T19', 'vin_v': 12, 'vout_v': 1.2, 'iout_a': 10, 'fsw_hz': 500000,
        'inductance_h': 1e-6, 'secondary_inductance_h': 1.3e-6, 'transfer_capacitance_f': 20e-6}}))
    for code, topology in [('T20', 'HALF_BRIDGE'), ('T21', 'FULL_BRIDGE')]:
        result.append(_example('psd-' + code, code + ' · LLC ' + topology,
             {'action': 'llc.analyze', 'spec': {**LLC_DEFAULTS, 'primary_topology': topology, 'primary_turns': 15 if code == 'T20' else 30}}))
    buck = {'topology': 'T01', 'vin_v': 12, 'vout_v': 5, 'iout_a': 3, 'fsw_hz': 100000, 'inductance_h': 47e-6}
    result.extend([
        _example('psd-loop', 'Buck 模拟补偿环路', {'action': 'powerstage.loop', 'plant': {'topology': 'buck', 'vin_v': 12, 'vout_v': 5, 'iout_a': 3, 'fsw_hz': 100000, 'inductance_h': 47e-6, 'capacitance_f': 100e-6, 'esr_ohm': .02}, 'compensator': {'network': 'type_ii', 'r1_ohm': 10000, 'r2_ohm': 10000, 'c1_f': 100e-9, 'c2_f': 1e-9}}),
        _example('psd-suggest', 'Buck 电感纹波目标建议', {'action': 'powerstage.suggest', 'inputs': buck, 'targets': {'ripple_pp_a': .6, 'max_duty': .45}}),
        _example('psd-corners', 'Buck 电压/负载角落扫描', {'action': 'powerstage.corners', 'inputs': buck, 'corner_request': {'input_voltages_v': [10, 12, 14], 'output_currents_a': [2, 3], 'inductance_factors': [1.0], 'capacitance_factors': [1.0]}}),
    ])
    return result


def catalog():
    """Actual callable operations and examples; qualification is reported separately."""
    modules = [
        {'id': 'powerstage', 'title': '功率级设计 · T01–T24',
         'description': '22 个直接周期模型；T20/T21 使用 LLC 内核。波形、应力、独立器件损耗、项目与 HTML 报告。',
         'actions': ['project.prepare', 'powerstage.calculate', 'powerstage.load', 'powerstage.save', 'powerstage.report',
                     'powerstage.loop', 'powerstage.suggest', 'powerstage.corners'],
         'examples': _project_examples(), 'cli': {'command': 'power-stage-design', 'commands': CLI_COMMANDS['power-stage-design']}},
        {'id': 'llc', 'title': 'LLC 谐振变换器',
         'description': '共用 Python LLC 模型：FHA/HB/TD、器件损耗、磁件、控制、优化与报告；CLI 提供高级参数。',
         'actions': ['llc.analyze', 'llc.defaults', 'llc.optimize', 'llc.cores', 'llc.report', 'cli'],
         'examples': [_example('llc-baseline', '400 V → 53 V / 3 kW', {'action': 'llc.analyze', 'spec': dict(LLC_DEFAULTS)}),
                      _example('llc-waveforms', 'LLC 谐振波形与 CSV', {'action': 'cli', 'command': 'llc-design', 'args': ['waveforms', '--samples', '512', '--output', 'exports/llc-waveforms']}),
                      _example('llc-optimization', 'LLC 小范围优化', {'action': 'llc.optimize', 'spec': dict(LLC_DEFAULTS), 'sweep': {'ln_ratio': [4, 5], 'q_full_load': [0.3, 0.5]}})],
         'cli': {'command': 'llc-design', 'commands': CLI_COMMANDS['llc-design']}},
        {'id': 'pfc', 'title': 'PFC 工程计算',
         'description': 'PFC 尺寸、器件/磁件/热/损耗、设计空间扫描；单相 TTPL 双环可从高级 CLI 运行。',
         'actions': ['ttpl.analyze', 'cli'],
         'examples': [_example('ttpl-sizing', 'TTPL 3.3 kW 尺寸设计', {'action': 'ttpl.analyze', 'spec': dict(TTPL_DEFAULTS)}),
                      _example('pfc-run', '双相 PFC 7.1 kW 计算', {'action': 'cli', 'command': 'pfc-design', 'args': ['run', '--no-plot']}),
                      _example('ttpl-loop', 'TTPL 电流/电压控制实验室', {'action': 'cli', 'command': 'pfc-control-lab', 'args': ['--switch-samples', '200', '--output', 'exports/ttpl']})],
         'cli': {'command': 'pfc-design', 'commands': CLI_COMMANDS['pfc-design']}},
        {'id': 'vienna', 'title': 'Vienna 三相 PFC', 'description': 'ABC 控制、母线/中点平衡、波形、应力/损耗与控制导出。',
         'actions': ['cli'], 'examples': [_example('vienna-baseline', '400 V / 700 V / 10 kW', {'action': 'cli', 'command': 'vienna-control-lab', 'args': ['--output', 'exports/vienna']})],
         'cli': {'command': 'vienna-control-lab', 'commands': []}},
        {'id': 'dab', 'title': 'DAB TPS', 'description': 'TPS 工作点、周期 L/L+Cp 波形、功率/回流/电容应力；保持正向功率模型边界。',
         'actions': ['dab.analyze'], 'examples': [_example('dab-baseline', '400 V / 80 kHz 单工作点',
             {'action': 'dab.analyze', 'config': json_safe(DAB_DEFAULTS)})]},
        {'id': 'control', 'title': '数字控制与滤波器', 'description': 'S2Z、PI/PID/Type-II/III、滤波器与响应；导出代码不代表主机编译已验证。',
         'actions': ['cli'], 'examples': [_example('control-pi', '40 kHz PI 离散化', {'action': 'cli', 'command': 'power-control-tools', 'args': ['s2z', '--kind', 'pi', '--fs', '40000', '--kp', '1', '--ti', '0.01']}),
              _example('control-filter', '二阶 1 kHz 低通', {'action': 'cli', 'command': 'power-control-tools', 'args': ['filter', '--fc', '1000']})],
         'cli': {'command': 'power-control-tools', 'commands': CLI_COMMANDS['power-control-tools']}},
        {'id': 'codegen', 'title': 'C99 固件参考生成', 'description': 'LLC/TTPL/Vienna 控制模板与设计记录；无板级 PWM/ADC 驱动，无手机本地 gcc 验证。',
         'actions': ['cli'], 'examples': [_example('codegen-llc', 'LLC C99 参考包', {'action': 'cli', 'command': 'power-control-codegen', 'args': ['llc', '--output', 'exports/c99-llc', '--allow-unvalidated']})],
         'cli': {'command': 'power-control-codegen', 'commands': CLI_COMMANDS['power-control-codegen']}},
    ]
    modules.append(_web_control_catalog())
    for module, method in [('mobile_toolbox', 'toolbox_catalog'), ('mobile_engineering', 'catalog_entries'), ('mobile_library', 'library_catalog')]:
        try:
            extension = importlib.import_module(module)
        except ModuleNotFoundError as exc:
            if exc.name != module:
                raise
            continue
        modules.extend(getattr(extension, method)())
    for module in modules:
        for example in module.get('examples', []):
            example['request'] = annotate_numbers(example['request'])
    capabilities = []
    for command, commands in CLI_COMMANDS.items():
        for sub in commands or ['(direct)']:
            capabilities.append({'id': f'cli:{command}:{sub}', 'status': 'available', 'qualification': 'not_run',
                                 'reason': 'Adapter registered for the existing Python command; consult validation evidence for tested commands and platforms.'})
    seen = set()
    for module in modules:
        for action in module['actions']:
            if action not in seen and action != 'cli':
                capabilities.append({'id': action, 'module': module['id'], 'status': 'available', 'qualification': 'platform_tests_required', 'reason': 'Calls existing Python calculations; consult per-platform test evidence, original model domains and unknown-term notes.'})
                seen.add(action)
    capabilities += [
        {'id': 'pdf-page-rendering', 'status': 'unsupported', 'reason': 'pdfplumber/pypdfium2 native PDF rendering is not bundled; fpdf2 PDF report generation is separate and supported.'},
        {'id': 'online-catalog-search', 'status': 'unsupported', 'reason': 'Only bundled public data and user-imported records work offline; online manufacturer lookup needs a network.'},
        {'id': 'native-gcc-verification', 'status': 'unsupported', 'reason': 'Pyodide cannot spawn the host compiler; generated code remains NOT_RUN until separately compiled and verified.'},
        {'id': 'native-ngspice', 'status': 'unsupported', 'reason': 'Requires a native executable or ctypes shared library; no qualified WASM ngspice is included.'},
        {'id': 'desktop-qt', 'status': 'unsupported', 'reason': 'Mobile HTML UI replaces Qt; Qt desktop windows are not bundled.'},
        {'id': 'instrument-acquisition', 'status': 'unsupported', 'reason': 'FRA import and analysis are supported; hardware acquisition is not implemented.'},
    ]
    return {'schema_version': SCHEMA_VERSION, 'modules': modules, 'capabilities': capabilities,
            'limitations': LIMITATIONS, 'evidence': 'Callable adapter inventory, not proof of Android/iOS qualification.'}


@contextmanager
def _workspace():
    root = root_path()
    root.mkdir(parents=True, exist_ok=True)
    previous = Path.cwd()
    old_temp = tempfile.tempdir
    temp = root / '.tmp'
    temp.mkdir(exist_ok=True)
    config = {'MPLCONFIGDIR': str(root / '.matplotlib'), 'XDG_CACHE_HOME': str(root / '.cache'), 'XDG_CONFIG_HOME': str(root / '.config'), 'MPLBACKEND': 'Agg', 'POWER_DESIGN_TOOLKIT_DEVICE_LIBRARY': str(root / 'user-libraries/llc-devices.json'), 'POWER_DESIGN_TOOLKIT_PFC_DEVICE_LIBRARY': str(root / 'user-libraries/pfc-devices.json'), 'POWER_DESIGN_TOOLKIT_PFC_CORE_LIBRARY': str(root / 'user-libraries/pfc-cores.json')}
    old_config = {k: os.environ.get(k) for k in config}
    os.environ.update(config)
    tempfile.tempdir = str(temp)
    os.chdir(root)
    try:
        yield root
    finally:
        os.chdir(previous)
        tempfile.tempdir = old_temp
        for k, v in old_config.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v


def _project(request):
    request = restore_numbers(request)
    from power_stage_design.models import DesignInputs
    from power_stage_design.project import read_project, project_document
    if 'path' in request and request.get('action') == 'powerstage.load':
        return read_project(user_path(request['path']))
    if 'project' in request:
        # Preserve desktop read/recompute validation and old-project compatibility.
        path = user_path('.tmp/import-project.json', create_parent=True)
        path.write_text(json.dumps(request['project'], allow_nan=False), encoding='utf-8')
        return read_project(path)
    values = request.get('inputs')
    if not isinstance(values, dict):
        raise ValueError('Provide inputs or a complete saved project')
    inputs = DesignInputs(**values)
    names = ['loop_settings', 'selected_device', 'corner_request', 'parameter_suggestion',
             'loop_request', 'synchronous_buck_devices', 'switch_devices']
    document = project_document(inputs, **{k: request[k] for k in names if k in request})
    return inputs, document


def _stage_result(inputs, document, count):
    from power_stage_design.topologies import calculate_stage
    from power_stage_design.schematic import svg_schematic
    if type(count) is not int or not 64 <= count <= 4096:
        raise ValueError('sample_count must be an integer in [64, 4096]')
    result = calculate_stage(inputs)
    waves, plots = {}, []
    for key, device in result.waveforms.items():
        curves = {}
        for name, wave, unit in [('current', device.current_a, 'A'), ('voltage', device.voltage_v, 'V')]:
            x, y = wave.sample(count=count)
            curves[name] = {'x': x, 'y': y, 'statistics': wave.statistics(), 'unit': unit}
            plots.append({'title': f'{key} {device.label} {name}', 'x': x, 'x_unit': 's',
                          'traces': [{'name': key, 'y': y, 'unit': unit}]})
        waves[key] = {'label': device.label, **curves}
    losses = None
    if result.topology_id in {'T22', 'T23', 'T24'}:
        from power_stage_design.multi_switch_losses import assess_switch_devices
        record = document.get('synchronous_buck_devices') if result.topology_id == 'T22' else document.get('switch_devices')
        losses = assess_switch_devices(result, record)
    return {'summary': {k: getattr(result, k) for k in ['topology_id', 'duty', 'mode', 'metrics', 'stress', 'design_id', 'assumptions', 'warnings', 'provenance', 'model_version']},
            'waveforms': waves, 'plots': plots, 'project': annotate_numbers(document), 'losses': losses,
            'schematic_svg': svg_schematic(result.topology_id, device_keys=set(result.waveforms))}


def _powerstage(action, request):
    if action == 'powerstage.loop':
        from power_stage_design.loop import LoopPlant, Compensator, analyze_loop, synthesize_compensator
        plant = LoopPlant(**request.get('plant', {}))
        if request.get('synthesize'):
            return synthesize_compensator(plant, **request['synthesize'])
        result = analyze_loop(plant, Compensator(**request.get('compensator', {})))
        import numpy as np
        plots = [{'title': 'Loop gain (dB)', 'x': result.frequency_hz, 'x_scale': 'log',
                  'traces': [{'name': 'Loop', 'y': 20 * np.log10(np.abs(result.loop_response)), 'unit': 'dB'}]}]
        return {'analysis': result, 'plots': plots, 'summary': result.metrics}
    inputs, document = _project(request)
    if action == 'powerstage.save':
        from power_stage_design.project import write_json
        path = user_path(request.get('path', 'projects/powerstage.json'), create_parent=True)
        write_json(document, path)
        return {'project': annotate_numbers(document), 'path': _relative(path)}
    if action == 'powerstage.suggest':
        from power_stage_design.suggestions import suggest_parameters, SuggestionTargets
        proposal = suggest_parameters(inputs, SuggestionTargets(**request['targets']))
        return {'proposal': proposal.record(), 'inputs': proposal.inputs, 'summary': {'metrics': proposal.result.metrics, 'duty': proposal.result.duty, 'design_id': proposal.result.design_id}, 'assumptions': proposal.assumptions}
    if action == 'powerstage.corners':
        from power_stage_design.corners import analyze_corners, CornerRequest
        from power_stage_design.project import _validate_device
        selected = document.get('selected_device')
        return analyze_corners(inputs, CornerRequest(**request['corner_request']),
                               loop_settings=document.get('loop_settings'), selected_device=_validate_device(selected) if selected else None)
    if action == 'powerstage.report':
        from power_stage_design.topologies import calculate_stage
        from power_stage_design.report import write_report
        from power_stage_design.loop import LoopPlant, Compensator, analyze_loop
        from power_stage_design.corners import CornerRequest, analyze_corners
        from power_stage_design.project import _validate_device
        settings = document.get('loop_settings')
        loop = analyze_loop(LoopPlant(**settings['plant']), Compensator(**settings['compensator'])) if settings else None
        selected = document.get('selected_device')
        sweep = analyze_corners(inputs, CornerRequest(**document['corner_request']), loop_settings=settings,
                                selected_device=_validate_device(selected) if selected else None) if document.get('corner_request') else None
        path = user_path(request.get('path', 'exports/powerstage.html'), create_parent=True)
        write_report(calculate_stage(inputs), path, loop_result=loop, loop_settings=settings, corner_sweep=sweep,
                     **{k: document.get(k) for k in ['selected_device', 'parameter_suggestion', 'loop_request', 'synchronous_buck_devices', 'switch_devices']})
        return {'path': _relative(path), 'project': annotate_numbers(document)}
    if action in {'powerstage.calculate', 'powerstage.load'}:
        return _stage_result(inputs, document, request.get('sample_count', 512))
    raise UnsupportedOperation(f'Unknown power-stage action: {action}')


@contextmanager
def _native_guard():
    """Make CPython adapter tests obey the same native-process boundary as WASM."""
    import shutil
    import subprocess
    original_which, original_popen = shutil.which, subprocess.Popen
    original_expanduser = os.path.expanduser
    def which(command, *args, **kwargs):
        if Path(str(command)).name in {'gcc', 'cc', 'clang', 'ngspice', 'cl', 'cl.exe', 'ngspice.exe'}:
            return None
        return original_which(command, *args, **kwargs)
    def blocked(*args, **kwargs):
        raise OSError('Native subprocess execution is unavailable in the offline mobile runtime')
    def expanduser(path):
        # A legacy PFC export defaults to ~/pfc_design/output; keep it in mobilefs.
        if str(path).startswith('~'):
            return str(root_path() / str(path).lstrip('~/'))
        return original_expanduser(path)
    shutil.which, subprocess.Popen, os.path.expanduser = which, blocked, expanduser
    try:
        yield
    finally:
        shutil.which, subprocess.Popen, os.path.expanduser = original_which, original_popen, original_expanduser


def _cli(request):
    import click
    from click.testing import CliRunner
    command = request.get('command')
    args = request.get('args', [])
    if not isinstance(args, list) or any(not isinstance(x, str) for x in args):
        raise ValueError('CLI args must be an array of strings; shell commands are not accepted')
    for path, text in request.get('files', {}).items():
        target = user_path(path, create_parent=True)
        if not isinstance(text, str) or len(text.encode()) > MAX_INPUT_BYTES:
            raise ValueError('CLI input files must be bounded UTF-8 text')
        target.write_text(text, encoding='utf-8')
    if command == 'power-stage-design':
        if args == ['--help']:
            return {'command': command, 'args': args, 'exit_code': 0, 'stdout': 'usage: power-stage-design PROJECT --report REPORT\nOffline mobile execution requires a saved PSD project and an HTML report path.\n'}
        if len(args) != 3 or args[1] != '--report':
            raise ValueError('Mobile PSD CLI requires [project.json, --report, report.html]; desktop GUI is unavailable')
        from power_stage_design.project import read_project
        _, project = read_project(user_path(args[0]))
        return _powerstage('powerstage.report', {'project': project, 'path': args[2]})
    if command not in CLI_MODULES:
        raise UnsupportedOperation('Unknown command; only catalogued toolkit commands are allowed')
    if any(v == 'gui' for v in args):
        raise UnsupportedOperation('Qt GUI is unavailable; use the mobile forms')
    cli = importlib.import_module(CLI_MODULES[command]).cli
    old_convert, old_invoke = click.Path.convert, click.Command.invoke
    def convert(path_type, value, param, ctx):
        if value is not None:
            user_path(value)
        return old_convert(path_type, value, param, ctx)
    def invoke(cmd, ctx):
        # Legacy PFC CLI has string path options as well as typed click.Path.
        for key in ('save_plot', 'output', 'export_dir', 'path', 'config', 'fm_lut', 'csv'):
            value = ctx.params.get(key)
            if value is not None:
                user_path(value)
        return old_invoke(cmd, ctx)
    click.Path.convert, click.Command.invoke = convert, invoke
    try:
        with _native_guard():
            outcome = CliRunner().invoke(cli, args, catch_exceptions=True, color=False)
    finally:
        click.Path.convert, click.Command.invoke = old_convert, old_invoke
    result = {'command': command, 'args': args, 'exit_code': outcome.exit_code, 'stdout': outcome.output,
              'native_verification': 'NOT_RUN: no host gcc/ngspice in mobile runtime'}
    try:
        result['data'] = json.loads(outcome.output)
    except (ValueError, TypeError):
        pass
    if outcome.exit_code:
        result['error'] = {'type': type(outcome.exception).__name__, 'message': str(outcome.exception) if str(outcome.exception) not in {'1', '2'} else outcome.output[-2000:]}
    return result


def _web_control_catalog():
    context = {'spec': dict(LLC_DEFAULTS), 'load_fraction': 1.0, 'sample_time_s': 20e-6}
    controller = {'kind': 'pi', 'kp': .002, 'ti_s': .003, 'output_min': 0.0, 'output_max': 1.0}
    shared = {'plant_context': context, 'controller': controller}
    examples = [
        _example('web-control-plant', 'LLC FM 小信号对象', {'action': 'web.control.plant', 'payload': context}),
        _example('web-control-compensator', 'LLC PI 目标合成', {'action': 'web.control.compensator', 'payload': {'plant_context': context, 'type': 'pi', 'target_bandwidth_hz': 500, 'target_phase_margin_deg': 60}}),
        _example('web-control-bode', 'LLC 电压环 Bode', {'action': 'web.control.bode', 'payload': shared}),
        _example('web-control-loop', 'LLC 环路裕度', {'action': 'web.control.loop_gain', 'payload': shared}),
        _example('web-control-digital', 'LLC 数字控制器与 C 文本', {'action': 'web.control.digital_controller', 'payload': shared}),
        _example('web-control-protection', 'LLC 保护阈值', {'action': 'web.control.protection', 'payload': context}),
        _example('web-control-report', 'LLC 环路 PDF 报告', {'action': 'web.control.report', 'payload': shared, 'path': 'exports/llc-control.pdf'}),
        _example('llc-pdf', 'LLC PDF 报告', {'action': 'llc.report', 'spec': dict(LLC_DEFAULTS), 'format': 'pdf'}),
        _example('llc-xlsx', 'LLC Excel 报告', {'action': 'llc.report', 'spec': dict(LLC_DEFAULTS), 'format': 'xlsx'}),
    ]
    return {'id': 'web-control', 'title': 'LLC 控制与报告服务', 'description': '直接调用原 Web 工程服务，无 HTTP 服务；参数、裕度和报告复用同一内核。', 'actions': [e['request']['action'] for e in examples], 'examples': examples}


def _web_control(action, request):
    from backend.schemas import control_schema as schemas
    from backend.services.control import plant, compensator, loop_gain, digital_controller
    payload = request.get('payload', {})
    name = action.rsplit('.', 1)[-1]
    if name == 'plant':
        return plant.plant_response(schemas.PlantContext(**payload))
    if name == 'compensator':
        return compensator.design_compensator(schemas.CompensatorRequest(**payload))
    if name == 'protection':
        return digital_controller.protection_supervisor(schemas.PlantContext(**payload))
    if name == 'digital_controller':
        data = schemas.DigitalControllerRequest(**payload)
        return digital_controller.digital_controller_response(data.plant_context, data.controller)
    if name in {'bode', 'loop_gain'}:
        data = schemas.LoopGainRequest(**payload)
        fn = loop_gain.bode_response if name == 'bode' else loop_gain.loop_gain_response
        result = fn(data.plant_context, data.controller, data.frequencies_hz)
        if name == 'bode':
            result['plots'] = [{'title': 'LLC loop Bode', 'x': result['frequencies_hz'], 'x_scale': 'log', 'traces': [{'name': key, 'y': value['magnitude_db'], 'unit': 'dB'} for key, value in result['responses'].items()]}]
        return result
    if name == 'report':
        from webapp.reporting import build_control_pdf_report
        data = build_control_pdf_report(schemas.ControlReportRequest(**payload))
        path = user_path(request.get('path', 'exports/llc-control.pdf'), create_parent=True)
        path.write_bytes(data)
        return {'path': _relative(path), 'size': len(data)}
    raise UnsupportedOperation('Unknown web control action')


def _call(action, request):
    if action == 'project.prepare':
        return project_request_from_text(request['text'])
    if action == 'catalog':
        return catalog()
    if action in {'example', 'examples'}:
        examples = [x for m in catalog()['modules'] for x in m.get('examples', [])]
        if action == 'examples':
            return examples
        for item in examples:
            if item['id'] == request.get('id'):
                return item
        raise ValueError('Unknown example id')
    if action.startswith('powerstage.'):
        return _powerstage(action, request)
    if action == 'cli':
        return _cli(request)
    if action == 'files.list':
        return _files()
    if action == 'files.read':
        path = user_path(request['path'])
        if path.stat().st_size > MAX_FILE_BYTES:
            raise ValueError('File exceeds 32 MiB export limit')
        encoding = request.get('encoding', 'text')
        if encoding not in {'text', 'base64'}:
            raise ValueError('encoding must be text or base64')
        data = path.read_bytes()
        return {'path': _relative(path), 'encoding': encoding, 'mime': mimetypes.guess_type(path.name)[0] or 'application/octet-stream',
                'text': data.decode('utf-8')} if encoding == 'text' else {'path': _relative(path), 'encoding': encoding,
                'mime': mimetypes.guess_type(path.name)[0] or 'application/octet-stream', 'base64': base64.b64encode(data).decode('ascii')}
    if action == 'files.write':
        path = user_path(request['path'], create_parent=True)
        if ('text' in request) == ('base64' in request):
            raise ValueError('Provide exactly one of text or base64')
        data = request['text'].encode('utf-8') if 'text' in request else base64.b64decode(request['base64'], validate=True)
        if len(data) > MAX_FILE_BYTES:
            raise ValueError('File exceeds 32 MiB import limit')
        path.write_bytes(data)
        return {'path': _relative(path), 'size': len(data)}
    if action.startswith('web.control.'):
        return _web_control(action, request)
    if action == 'llc.report':
        from webapp.reporting import build_pdf_report, build_excel_report
        format = request.get('format', 'pdf')
        if format not in {'pdf', 'xlsx'}:
            raise ValueError('LLC report format must be pdf or xlsx')
        data = build_pdf_report(request.get('spec', {}), request.get('project', ''), request.get('engineer', '')) if format == 'pdf' else build_excel_report(request.get('spec', {}))
        path = user_path(request.get('path', 'exports/llc-report.' + format), create_parent=True)
        path.write_bytes(data)
        return {'path': _relative(path), 'size': len(data)}
    if action in {'llc.analyze', 'llc.defaults', 'llc.optimize', 'llc.cores'}:
        from webapp import service
        if action == 'llc.defaults':
            return service.default_payload()
        if action == 'llc.cores':
            return service.core_catalog()
        if action == 'llc.optimize':
            return service.optimize_llc({'spec': request.get('spec', {}), 'sweep': request.get('sweep', {'ln_ratio': [4, 5], 'q_full_load': [0.3, 0.5]}), 'weights': request.get('weights', {})})
        result = service.analyze_llc(request.get('spec', {}))
        curves = result.get('gain_map', {}).get('curves', [])
        if curves:
            result['plots'] = [{'title': 'LLC gain', 'x': curves[0]['frequency_hz'], 'x_unit': 'Hz', 'traces': [{'name': str(c['load_fraction']), 'y': c['gain'], 'unit': 'gain'} for c in curves]}]
        return result
    if action == 'ttpl.analyze':
        from pfc_design.engineering.ttpl_design import TTPLDesignSpec, analyze_ttpl_design
        result = analyze_ttpl_design(TTPLDesignSpec(**request.get('spec', {})))
        summary = {f.name: getattr(result, f.name) for f in fields(result) if f.name not in {'spec', 'nominal_trace', 'work_points'}}
        trace = result.nominal_trace
        return {'analysis': result, 'summary': summary, 'plots': [{'title': 'TTPL line-cycle current', 'x': trace.angle_deg, 'x_unit': 'deg', 'traces': [{'name': 'Inductor average', 'y': trace.average_inductor_current_a, 'unit': 'A'}, {'name': 'Peak', 'y': trace.inductor_peak_a, 'unit': 'A'}, {'name': 'Valley', 'y': trace.inductor_valley_a, 'unit': 'A'}]}]}
    if action == 'dab.analyze':
        from dab_design.core import DABConfig, analyze_dab
        result = analyze_dab(DABConfig(**request.get('config', {})))
        plots = [{'title': 'DAB ' + str(point.vb_v) + ' V / ' + str(point.pref_w) + ' W', 'x': point.with_cp.time_s, 'x_unit': 's', 'traces': [{'name': key, 'y': values} for key, values in point.with_cp.signals.items()]} for point in result.points]
        return {'analysis': result, 'summary': [p.summary for p in result.points], 'plots': plots}
    if action.startswith('library.'):
        from mobile_library import library_dispatch
        return library_dispatch(action, request)
    if action.startswith('engineering.'):
        from mobile_engineering import dispatch_engineering
        return dispatch_engineering(action, {**request, '_path_root': root_path()})
    if action.startswith(('toolbox.', 'fra.', 'magnetics.', 'three_phase.', 'pll.', 'database.', 'control.')) or action in {'dab.optimize', 'dab.metrics'}:
        from mobile_toolbox import toolbox_dispatch
        return toolbox_dispatch(action, {**request, '_path_root': root_path()})
    raise UnsupportedOperation(f'Unknown action: {action}')


def _editable_result_transport(result):
    # These objects are intended to be submitted again. Curves and bulk kernel
    # output are deliberately excluded from number-type metadata.
    if isinstance(result, dict):
        for key in ('project', 'candidate', 'next_request', 'expert_document',
                    'definition', 'document', 'session', 'record'):
            if isinstance(result.get(key), dict):
                result[key] = annotate_numbers(result[key])
    return result


def dispatch(request):
    global _BUSY
    if _BUSY:
        return {'ok': False, 'action': None, 'files': [], 'warnings': [], 'error': {'type': 'BusyError', 'message': 'Run one calculation at a time'}}
    _BUSY = True
    notices, stream = [], io.StringIO()
    action, started = None, time.perf_counter()
    try:
        if isinstance(request, str):
            if len(request.encode()) > (MAX_FILE_BYTES * 4 // 3 + 65536):
                raise ValueError('Request exceeds the 32 MiB binary import budget')
            request = json.loads(request)
        if not isinstance(request, dict):
            raise ValueError('Request must be a JSON object')
        request = restore_numbers(request)
        _input(request)
        action = request.get('action')
        if not isinstance(action, str):
            raise ValueError('Request action must be a string')
        with _workspace(), redirect_stdout(stream), redirect_stderr(stream), _native_guard():
            result = _call(action, request)
            result = _editable_result_transport(json_safe(result, notices))
        ok = not (action == 'cli' and result.get('exit_code', 0) != 0)
        response = {'ok': ok, 'action': action, 'result': result, 'files': _files(), 'warnings': notices,
                    'stdout': stream.getvalue() + (result.get('stdout', '') if action == 'cli' else ''), 'elapsed_s': time.perf_counter() - started}
        if not ok:
            response['error'] = result.get('error', {'type': 'CLIError', 'message': 'CLI returned a nonzero exit status'})
        return response
    except Exception as exc:
        return {'ok': False, 'action': action, 'files': _files(), 'warnings': notices,
                'stdout': stream.getvalue(), 'elapsed_s': time.perf_counter() - started,
                'error': {'type': type(exc).__name__, 'message': str(exc)}}
    finally:
        _BUSY = False


def dispatch_json(request_json: str) -> str:
    return json.dumps(dispatch(request_json), ensure_ascii=False, allow_nan=False)
