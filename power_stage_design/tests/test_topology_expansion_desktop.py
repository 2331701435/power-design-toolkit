"""Native-capable desktop integration for T23/T24 and narrow-window forms."""
from __future__ import annotations

import json
import os
import time
from pathlib import Path

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
qt=pytest.importorskip("PySide6.QtWidgets")
from PySide6.QtCore import QCoreApplication, QEvent
from PySide6.QtWidgets import QPlainTextEdit

from power_stage_design.gui import PowerStageMainWindow
from power_stage_design.project import read_project
from power_stage_design.schematic import _circuit, layout
from power_stage_design.synchronous_buck_losses import example_synthetic_devices


@pytest.fixture(scope="module")
def app():
    app=qt.QApplication.instance() or qt.QApplication([])
    yield app
    app.processEvents()


@pytest.fixture
def window(app):
    view=PowerStageMainWindow()
    view.resize(1000,720)
    view.show()
    app.processEvents()
    yield view
    view.close()
    view.deleteLater()
    QCoreApplication.sendPostedEvents(None,QEvent.Type.DeferredDelete)
    app.processEvents()


def settled(app, window):
    deadline=time.monotonic()+30
    while window._jobs or window._timer.isActive():
        app.processEvents()
        assert time.monotonic()<deadline, window.status.text()
        time.sleep(.005)
    app.processEvents()
    assert window.result is not None, window.status.text()


def select_preset(app, window, topology):
    window.topology_combo.setCurrentIndex(window.topology_combo.findData(topology))
    window.preset_button.click()
    settled(app,window)
    assert window.result.topology_id==topology


def records(topology):
    base=example_synthetic_devices()
    keys=("Q1","Q2","Q3","Q4") if topology=="T23" else ("Q1","Q2")
    return {key:{**base["Q1" if key in {"Q1","Q3"} else "Q2"],
                 "part_number":"Synthetic "+key,
                 "source_note":"Synthetic arithmetic only.\nLong reference text retained and wrapped; not a real part. "*4}
            for key in keys}


@pytest.mark.parametrize("filename,topology",[("four-switch-buck.json","T23"),
    ("four-switch-boost.json","T23"),("four-switch-unity.json","T23"),
    ("active-clamp-flyback.json","T24")])
def test_public_projects_open_recompute_and_select_every_branch(app,window,filename,topology):
    source=Path(__file__).resolve().parents[2]/"examples/power_stage_design"/filename
    original,document=read_project(source)
    window.open_from(source)
    settled(app,window)
    assert window.result.topology_id==topology
    assert window.current_inputs()==original
    assert window.switch_devices()==document["switch_devices"]
    assert not window.tabs.isTabEnabled(window.tabs.indexOf(window.loop_tab))
    assert not window.suggest_button.isEnabled()
    assert window.tabs.isTabVisible(window.multi_switch_tab_index)
    assert not window.tabs.isTabVisible(window.synchronous_buck_tab_index)
    for key in window.result.waveforms:
        window.select_component(key)
        assert window.component_combo.currentData()==key
        assert window.current_plot.listDataItems()
    assert set(window.result.waveforms)<={part.key for part in layout(topology)[0]}
    if topology=="T24":
        assert window.clamp_capacitance.value()==pytest.approx(10000)
        assert "Lm" in window._input_form.labelForField(window.input_widgets["inductance_h"]).text()
        assert "ZVS" in window.topology_scope.text()
    else:
        assert original.four_switch_options.modulation==window.four_switch_modulation.currentData()


@pytest.mark.parametrize("topology",["T23","T24"])
def test_independent_switch_snapshot_save_report_and_legacy_isolation(app,window,tmp_path,topology):
    select_preset(app,window,topology)
    editor=window.multi_switch_editor
    editor.restore(records(topology))
    window.calculate();settled(app,window)
    expected=editor.record()
    assert editor.last_assessment["total_loss_w"] is None
    target=tmp_path/(topology+".json")
    window.save_to(target)
    saved=json.loads(target.read_text(encoding="utf-8"))
    assert saved["switch_devices"]==expected
    assert saved["selected_device"] is None
    assert "synchronous_buck_devices" not in saved
    editor.editors["Q1"]["rds_on_ohm"].setText("0.037")
    assert window.result is None
    window.calculate();settled(app,window)
    window.open_from(target);settled(app,window)
    assert editor.record()==expected
    report=tmp_path/(topology+".html")
    window.report_to(report)
    text=report.read_text(encoding="utf-8")
    assert topology in text and "Synthetic Q1" in text and "Synthetic Q2" in text
    for old in ("T22","T01"):
        select_preset(app,window,old)
        assert window.switch_devices() is None
        assert window.multi_switch_editor.last_assessment is None
        if old=="T22":assert window.synchronous_buck_devices()=={"Q1":None,"Q2":None}


def test_modulation_change_is_physical_and_saved(app,window,tmp_path):
    select_preset(app,window,"T23")
    before=window.result.design_id
    window.four_switch_modulation.setCurrentIndex(window.four_switch_modulation.findData("buck_boost"))
    settled(app,window)
    assert window.result.provenance["modulation"]=="buck_boost"
    assert window.result.design_id!=before
    target=tmp_path/"dual-pwm.json"
    window.save_to(target)
    window.four_switch_modulation.setCurrentIndex(window.four_switch_modulation.findData("buck"))
    settled(app,window)
    window.open_from(target);settled(app,window)
    assert window.four_switch_modulation.currentData()=="buck_boost"
    assert window.result.inputs.four_switch_options.modulation=="buck_boost"


def test_clamp_pending_invalid_numeric_text_cannot_export(app,window,tmp_path):
    select_preset(app,window,"T24")
    window.clamp_capacitance.lineEdit().setText("not-a-number")
    with pytest.raises(ValueError):window.save_to(tmp_path/"invalid.json")
    assert not (tmp_path/"invalid.json").exists()


def test_switch_topology_clears_four_channel_records(app,window):
    select_preset(app,window,"T23")
    window.multi_switch_editor.restore(records("T23"))
    window.calculate();settled(app,window)
    select_preset(app,window,"T24")
    assert set(window.switch_devices())=={"Q1","Q2"}
    assert all(value is None for value in window.switch_devices().values())
    select_preset(app,window,"T23")
    assert set(window.switch_devices())=={"Q1","Q2","Q3","Q4"}
    assert all(value is None for value in window.switch_devices().values())


@pytest.mark.parametrize("topology",["T22","T23","T24"])
def test_narrow_editor_layout_scrolls_without_compressing_fields(app,window,topology):
    select_preset(app,window,topology)
    editor=window.synchronous_buck_editor if topology=="T22" else window.multi_switch_editor
    editor.restore(records("T24" if topology=="T22" else topology))
    window.calculate();settled(app,window)
    window.tabs.setCurrentWidget(editor)
    window.resize(1000,720)
    app.processEvents()
    source=editor.editors["Q1"]["source_note"]
    assert isinstance(source,QPlainTextEdit)
    assert source.lineWrapMode()==QPlainTextEdit.LineWrapMode.WidgetWidth
    assert source.height()>=64
    assert source.width()>=170
    assert editor.device_tabs.height()>=175
    assert editor.device_scrolls["Q1"].verticalScrollBar().maximum()>0
    assert all(editor.table.columnWidth(i)>=85 for i in range(editor.table.columnCount()))
    assert editor.result_scroll.verticalScrollBar().maximum()>0 or editor.details.height()>0
    directory=os.environ.get("PSD_EXPANSION_EVIDENCE_DIR")
    if directory:
        output=Path(directory);output.mkdir(parents=True,exist_ok=True)
        scale=str(window.devicePixelRatioF()).replace(".","_")
        name=f"{topology}-editor-{scale}"
        assert window.grab().save(str(output/(name+".png")))
        (output/(name+".json")).write_text(json.dumps({
            "platform":app.platformName(),"device_pixel_ratio":window.devicePixelRatioF(),
            "window_size":[window.width(),window.height()],"topology":topology,
            "source_editor_size":[source.width(),source.height()],
            "device_form_scroll":editor.device_scrolls["Q1"].verticalScrollBar().maximum(),
            "table_column_widths":[editor.table.columnWidth(i) for i in range(editor.table.columnCount())],
            "result_scroll":editor.result_scroll.verticalScrollBar().maximum(),
        },ensure_ascii=False,indent=2),encoding="utf-8")


@pytest.mark.parametrize("topology",["T23","T24"])
def test_new_schematic_terminals_are_wired_to_their_named_nodes(topology):
    def lies(point,line):
        x,y=point;a,b,c,d=line
        return (a==c==x and min(b,d)<=y<=max(b,d)) or (b==d==y and min(a,c)<=x<=max(a,c))
    circuit=_circuit(topology)
    for element in circuit.elements:
        for net,point in zip(element.nets,element.terminals):
            assert {name for name,line in circuit.routes if lies(point,line)}=={net},(element.key,net,point)
    for net,line in circuit.routes:
        for point in (line[:2],line[2:]):
            assert all(other==net or not lies(point,segment) for other,segment in circuit.routes),(net,point)
    parts={part.key:part for part in circuit.elements}
    if topology=="T23":
        assert parts["Q3"].nets==("OUT","B")
        assert parts["L1"].nets==("A","B")
    else:
        assert parts["Q2"].nets==("CC","SW")
        assert parts["Cclamp"].nets==("CC","VIN")
        assert parts["Llk"].nets==("VIN","P")
        assert parts["primary"].nets==("P","SW")


@pytest.mark.parametrize("topology",["T23","T24"])
def test_native_schematic_labels_clear_wires_and_source_return(app,topology):
    from PySide6.QtCore import QRectF
    from PySide6.QtGui import QFont,QFontMetricsF
    circuit=_circuit(topology)
    font=QFont("sans-serif");font.setPixelSize(12)
    metrics=QFontMetricsF(font)
    boxes=[]
    for part in circuit.elements:
        width=metrics.horizontalAdvance(part.label)
        x=part.x+part.label_dx
        x-=width if part.label_dx<0 else width/2 if part.label_dx==0 else 0
        y=part.y+part.label_dy
        box=QRectF(x,y-metrics.ascent(),width,metrics.height())
        assert not any(box.intersects(other) for other in boxes),(topology,part.key,"label overlap")
        boxes.append(box)
        for _net,(x1,y1,x2,y2) in circuit.routes:
            vertical=x1==x2 and box.left()<x1<box.right() and max(min(y1,y2),box.top())<min(max(y1,y2),box.bottom())
            horizontal=y1==y2 and box.top()<y1<box.bottom() and max(min(x1,x2),box.left())<min(max(x1,x2),box.right())
            assert not(vertical or horizontal),(topology,part.key,"label crosses wire")
    if topology=="T24":
        # svg_schematic draws the common source return only to y=235.
        # A taller circuit must explicitly continue that physical copper.
        assert ("GND",(35,235,35,365)) in circuit.routes
