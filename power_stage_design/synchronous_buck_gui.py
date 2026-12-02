"""Independent Q1/Q2 datasheet inputs and partial-loss evidence for T22."""
from __future__ import annotations

from PySide6.QtCore import Signal
from PySide6.QtWidgets import (
    QCheckBox, QComboBox, QFormLayout, QGroupBox, QHeaderView, QLabel,
    QLineEdit, QScrollArea, QTabWidget, QTableWidget, QTableWidgetItem,
    QVBoxLayout, QWidget,
)

from .synchronous_buck_losses import assess_synchronous_buck, validate_synchronous_buck_devices

_DEVICE_FIELDS = (
    ("part_number", "器件型号", "text"),
    ("source_url", "公开数据手册链接", "text"),
    ("source_note", "数据来源：版本 / 页码 / 图表", "text"),
    ("junction_temperature_c", "计算结温 / °C", "number"),
    ("gate_voltage_v", "实际驱动电压 VGS / V", "number"),
    ("gate_resistance_ohm", "实际栅极电阻 / Ω", "number"),
    ("voltage_rating_v", "VDS 额定 / V", "number"),
    ("current_rating_a", "ID 额定 / A", "number"),
    ("rds_on_ohm", "参考 RDS(on) / Ω", "number"),
    ("rds_reference_temperature_c", "RDS(on) 参考温度 / °C", "number"),
    ("rds_reference_gate_voltage_v", "RDS(on) 参考 VGS / V", "number"),
    ("rds_temperature_coefficient_per_c", "RDS(on) 温度系数 / °C⁻¹", "number"),
    ("rds_temperature_note", "温度系数来源 / 线性近似范围", "text"),
)
_SWITCHING_FIELDS = (
    ("eon_j", "Eon / J（留空为未知）", "number"),
    ("eoff_j", "Eoff / J（留空为未知）", "number"),
    ("reference_voltage_v", "能量参考 VDS / V", "number"),
    ("reference_current_a", "能量参考电流 / A", "number"),
    ("reference_temperature_c", "能量参考结温 / °C", "number"),
    ("reference_gate_voltage_v", "能量参考 VGS / V", "number"),
    ("reference_gate_resistance_ohm", "能量参考栅极电阻 / Ω", "number"),
    ("source_url", "能量来源链接", "text"),
    ("source_note", "能量来源图表 / 测试电路与条件", "text"),
    ("scaling_assumption", "V·I 线性缩放假设及适用范围", "text"),
    ("energy_scope", "能量范围：是否包含 Coss / Qrr / 换流", "text"),
)


def _display(value):
    if value is None:
        return "未知"
    return f"{value:.7g}" if isinstance(value, (float, int)) else str(value)


class SynchronousBuckDeviceWidget(QWidget):
    """Blank fields mean unknown; typed text is never silently clamped to zero."""

    changed = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self._restoring = False
        self.last_assessment = None
        root = QVBoxLayout(self)
        note = QLabel(
            "独立同步 Buck：理想正电流 CCM，零死区、零压降。器件损耗是固定波形上的数据手册估算，"
            "不反馈到占空比或波形。未填数值保持未知；额定比较不代替温升、SOA 或动态尖峰检查。"
        )
        note.setWordWrap(True)
        root.addWidget(note)
        self.editors = {}
        self.enabled_devices = {}
        self.kind_combos = {}
        self.switching_enabled = {}
        self.device_tabs = QTabWidget()
        root.addWidget(self.device_tabs)
        for key, title in (("Q1", "Q1 · 高侧"), ("Q2", "Q2 · 低侧")):
            page = QWidget()
            page_root = QVBoxLayout(page)
            enabled = QCheckBox(f"指定 {key} 的独立器件数据")
            enabled.setObjectName(f"sync_buck_{key}_enabled")
            self.enabled_devices[key] = enabled
            page_root.addWidget(enabled)
            body = QWidget()
            body_root = QVBoxLayout(body)
            form = QFormLayout()
            body_root.addLayout(form)
            kind = QComboBox()
            kind.addItem("公开数据手册", "datasheet")
            kind.addItem("合成数据 · 仅用于算术验证", "synthetic")
            self.kind_combos[key] = kind
            form.addRow("数据类型", kind)
            fields = {}
            self.editors[key] = fields
            self._add_fields(form, fields, key, _DEVICE_FIELDS)
            switch_enable = QCheckBox("录入参考 Eon / Eoff（未勾选保持未知）")
            self.switching_enabled[key] = switch_enable
            body_root.addWidget(switch_enable)
            switch_group = QGroupBox("开关能量参考条件")
            switch_form = QFormLayout(switch_group)
            self._add_fields(switch_form, fields, key, _SWITCHING_FIELDS, prefix="switching.")
            body_root.addWidget(switch_group)
            scope = QLabel(
                "只对条件匹配的高侧能量采用已声明的 V·I 线性缩放；开通用谷值、关断用峰值。"
                "低侧反向通流的换流过程不能套用硬开关 Eon/Eoff，保持未知。"
                "不额外叠加 Coss、Qrr；总损耗和完整效率保持未知。"
            )
            scope.setWordWrap(True)
            body_root.addWidget(scope)
            body_root.addStretch()
            page_root.addWidget(body)
            scroll = QScrollArea()
            scroll.setWidgetResizable(True)
            scroll.setWidget(page)
            self.device_tabs.addTab(scroll, title)
            body.setEnabled(False)
            switch_group.setEnabled(False)
            enabled.toggled.connect(body.setEnabled)
            enabled.toggled.connect(self._changed)
            switch_enable.toggled.connect(switch_group.setEnabled)
            switch_enable.toggled.connect(self._changed)
            kind.currentIndexChanged.connect(self._changed)
        self.summary = QLabel("尚无当前同步 Buck 结果。")
        self.summary.setWordWrap(True)
        root.addWidget(self.summary)
        self.table = QTableWidget(0, 7)
        self.table.setHorizontalHeaderLabels(["开关", "RDS(T) / Ω", "导通 / W", "开通 / W", "关断 / W", "已知部分和 / W", "总损耗"])
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        self.table.setMinimumHeight(110)
        self.table.setMaximumHeight(130)
        root.addWidget(self.table)
        self.details = QLabel()
        self.details.setWordWrap(True)
        root.addWidget(self.details)

    def _add_fields(self, form, fields, device, definitions, prefix=""):
        for name, label, _kind in definitions:
            field = QLineEdit()
            field.setPlaceholderText("留空为未知" if _kind == "number" else "")
            field.setObjectName(f"sync_buck_{device}_{prefix}{name}")
            field.textChanged.connect(self._changed)
            fields[prefix + name] = field
            form.addRow(label, field)

    def _changed(self, *_):
        if self._restoring:
            return
        self.clear_result()
        self.changed.emit()

    def clear_result(self):
        self.last_assessment = None
        self.summary.setText("器件或工况已改变；重算后显示当前损耗。")
        self.table.setRowCount(0)
        self.details.clear()

    def record(self):
        record = {}
        for key in ("Q1", "Q2"):
            if not self.enabled_devices[key].isChecked():
                record[key] = None
                continue
            fields = self.editors[key]
            device = {"data_kind": self.kind_combos[key].currentData()}
            for name, _label, kind in _DEVICE_FIELDS:
                value = fields[name].text().strip()
                if kind == "number":
                    try:
                        device[name] = float(value) if value else None
                    except ValueError as exc:
                        raise ValueError(f"{key} {name} 需要完整数值；留空表示未知") from exc
                else:
                    device[name] = value or None
            device["switching"] = None
            if self.switching_enabled[key].isChecked():
                switching = {}
                for name, _label, kind in _SWITCHING_FIELDS:
                    value = fields["switching." + name].text().strip()
                    if kind == "number":
                        try:
                            switching[name] = float(value) if value else None
                        except ValueError as exc:
                            raise ValueError(f"{key} 开关参数 {name} 需要完整数值") from exc
                    else:
                        switching[name] = value or None
                device["switching"] = switching
            record[key] = device
        return validate_synchronous_buck_devices(record)

    def restore(self, record):
        canonical = validate_synchronous_buck_devices(record or {})
        self._restoring = True
        try:
            for key, device in canonical.items():
                self.enabled_devices[key].setChecked(device is not None)
                self.kind_combos[key].setCurrentIndex(self.kind_combos[key].findData((device or {}).get("data_kind", "datasheet")))
                for name, _label, _kind in _DEVICE_FIELDS:
                    value = (device or {}).get(name)
                    self.editors[key][name].setText(format(value, ".17g") if isinstance(value, (float, int)) else value or "")
                switching = (device or {}).get("switching")
                self.switching_enabled[key].setChecked(switching is not None)
                for name, _label, _kind in _SWITCHING_FIELDS:
                    value = (switching or {}).get(name)
                    self.editors[key]["switching." + name].setText(format(value, ".17g") if isinstance(value, (float, int)) else value or "")
        finally:
            self._restoring = False
        self.clear_result()

    def show_assessment(self, result):
        if result is None or result.topology_id != "T22":
            self.clear_result()
            return
        try:
            assessment = assess_synchronous_buck(result, self.record())
        except (ValueError, TypeError) as exc:
            self.clear_result()
            self.summary.setText("器件参数无效：" + str(exc))
            return
        self.last_assessment = assessment
        self.summary.setText(
            f"已知导通项 {_display(assessment.get('known_conduction_loss_w'))} W；"
            f"已知损耗部分和 {_display(assessment.get('known_loss_subtotal_w'))} W。"
            "完整总损耗、效率与热结果未知。"
        )
        self.table.setRowCount(2)
        details = []
        for row, key in enumerate(("Q1", "Q2")):
            item = assessment["devices"][key]
            values = [key, item.get("rds_at_temperature_ohm"), item.get("known_conduction_loss_w"),
                      item.get("eon_loss_w"), item.get("eoff_loss_w"), item.get("known_loss_subtotal_w"), "未知"]
            for col, value in enumerate(values):
                self.table.setItem(row, col, QTableWidgetItem(_display(value)))
            missing = item.get("unknown_terms", [])
            violations = item.get("rating_violations", [])
            details.append(f"{key} 未知项：" + "；".join(map(str, missing)))
            if violations:
                details.append(f"{key} 额定警示：" + "；".join(map(str, violations)))
        self.details.setText("\n".join(details))

    def component_summary(self, key):
        if self.last_assessment is None or key not in ("Q1", "Q2"):
            return "同步 Buck 固定理想波形；器件损耗请见双开关数据手册页，未指定项保持未知。"
        item = self.last_assessment["devices"][key]
        return (f"{key} 导通项 {_display(item.get('known_conduction_loss_w'))} W；"
                f"已知开关项 {_display(item.get('known_switching_loss_w'))} W；"
                "完整损耗与热/SOA未知。低侧电流按漏极到源极参考可能为负，RMS覆盖整周期。")
