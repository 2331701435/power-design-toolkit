"""Independent MOSFET records and scrollable partial-loss evidence editors."""
from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QCheckBox, QComboBox, QFormLayout, QGroupBox, QHeaderView, QLabel,
    QLineEdit, QPlainTextEdit, QScrollArea, QSplitter, QTabWidget,
    QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget,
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
_ROLES = {
    "T22": (("Q1", "高侧"), ("Q2", "低侧")),
    "T23": (("Q1", "输入高侧"), ("Q2", "输入低侧"), ("Q3", "输出高侧"), ("Q4", "输出低侧")),
    "T24": (("Q1", "主开关"), ("Q2", "有源钳位")),
}
_NAMES = {"T22": "同步 Buck", "T23": "四开关非反相 Buck-Boost", "T24": "有源钳位反激"}
_SCOPE = {
    "T22": "严格正电流 CCM，零死区、零压降。低侧反向换流不能直接套用硬开关 Eon/Eoff。",
    "T23": "严格正电流 CCM，理想互补开关。所选调制决定各管是 PWM、常开或常关；反向换流损耗保持未知。",
    "T24": "按当前周期稳态波形评估主开关与钳位开关；钳位谐振和换流不自动等于 ZVS，未建模项保持未知。",
}
_LONG_TEXT = {"source_note", "rds_temperature_note", "scaling_assumption", "energy_scope"}


def _display(value):
    if value is None:
        return "未知"
    return f"{value:.7g}" if isinstance(value, (float, int)) else str(value)


class _RecordTextEdit(QPlainTextEdit):
    """A wrapped source/assumption field with the line-edit text API."""

    def __init__(self):
        super().__init__()
        self.setTabChangesFocus(True)
        self.setMinimumHeight(64)
        self.setMaximumHeight(90)
        self.setLineWrapMode(QPlainTextEdit.LineWrapMode.WidgetWidth)

    def text(self):
        return self.toPlainText()

    def setText(self, text):
        self.setPlainText(text)


class SynchronousBuckDeviceWidget(QWidget):
    """Shared editor; T22 defaults preserve the previous public GUI API."""

    changed = Signal()

    def __init__(self, parent=None, *, topology_id="T22"):
        super().__init__(parent)
        self._restoring = False
        self.last_assessment = None
        self.topology_id = topology_id
        root = QVBoxLayout(self)
        self.note = QLabel()
        self.note.setWordWrap(True)
        root.addWidget(self.note)
        self.editor_splitter = QSplitter(Qt.Orientation.Vertical)
        self.editor_splitter.setChildrenCollapsible(False)
        root.addWidget(self.editor_splitter, 1)
        self.device_tabs = QTabWidget()
        self.device_tabs.setMinimumHeight(175)
        self.editor_splitter.addWidget(self.device_tabs)
        results = QWidget()
        result_layout = QVBoxLayout(results)
        self.summary = QLabel("尚无当前结果。")
        self.summary.setWordWrap(True)
        result_layout.addWidget(self.summary)
        self.table = QTableWidget(0, 6)
        self.table.setHorizontalHeaderLabels(["开关 / 角色", "RDS(T) / Ω", "导通 / W", "开通 / W", "关断 / W", "已知部分和 / W"])
        self.table.verticalHeader().hide()
        self.table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.table.horizontalHeader().setMinimumSectionSize(85)
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
        self.table.horizontalHeader().setStretchLastSection(True)
        self.table.setMinimumHeight(120)
        result_layout.addWidget(self.table)
        self.details = QLabel()
        self.details.setWordWrap(True)
        self.details.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        result_layout.addWidget(self.details)
        result_layout.addStretch()
        self.result_scroll = QScrollArea()
        self.result_scroll.setWidgetResizable(True)
        self.result_scroll.setMinimumHeight(140)
        self.result_scroll.setWidget(results)
        self.editor_splitter.addWidget(self.result_scroll)
        self.editor_splitter.setSizes([410, 230])
        self._build_device_pages()

    def _build_device_pages(self):
        while self.device_tabs.count():
            page = self.device_tabs.widget(0)
            self.device_tabs.removeTab(0)
            page.deleteLater()
        self.editors = {}
        self.enabled_devices = {}
        self.kind_combos = {}
        self.switching_enabled = {}
        self.device_scrolls = {}
        self.note.setText(
            _NAMES[self.topology_id] + "：" + _SCOPE[self.topology_id] +
            " 损耗按固定波形与数据手册计算，不反馈到电路；未填参数保持未知。"
        )
        for key, role in _ROLES[self.topology_id]:
            page = QWidget()
            page_root = QVBoxLayout(page)
            enabled = QCheckBox(f"指定 {key}（{role}）的独立器件数据")
            enabled.setObjectName(f"sync_buck_{key}_enabled")
            self.enabled_devices[key] = enabled
            page_root.addWidget(enabled)
            body = QWidget()
            body_root = QVBoxLayout(body)
            form = QFormLayout()
            form.setRowWrapPolicy(QFormLayout.RowWrapPolicy.WrapLongRows)
            form.setFieldGrowthPolicy(QFormLayout.FieldGrowthPolicy.AllNonFixedFieldsGrow)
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
            switch_form.setRowWrapPolicy(QFormLayout.RowWrapPolicy.WrapLongRows)
            switch_form.setFieldGrowthPolicy(QFormLayout.FieldGrowthPolicy.AllNonFixedFieldsGrow)
            self._add_fields(switch_form, fields, key, _SWITCHING_FIELDS, prefix="switching.")
            body_root.addWidget(switch_group)
            scope = QLabel("Eon/Eoff 必须保留测试条件、来源、缩放假设和能量范围。仅匹配的换流角色可使用；不额外叠加 Coss、Qrr，完整损耗和效率保持未知。")
            scope.setWordWrap(True)
            body_root.addWidget(scope)
            body_root.addStretch()
            page_root.addWidget(body)
            scroll = QScrollArea()
            scroll.setWidgetResizable(True)
            scroll.setWidget(page)
            self.device_scrolls[key] = scroll
            self.device_tabs.addTab(scroll, f"{key} · {role}")
            body.setEnabled(False)
            switch_group.setVisible(False)
            enabled.toggled.connect(body.setEnabled)
            enabled.toggled.connect(self._changed)
            switch_enable.toggled.connect(switch_group.setVisible)
            switch_enable.toggled.connect(self._changed)
            kind.currentIndexChanged.connect(self._changed)

    def set_topology(self, topology_id):
        if topology_id not in _ROLES:
            raise ValueError("Unsupported switch-device editor topology")
        if topology_id == self.topology_id:
            return
        self._restoring = True
        try:
            self.topology_id = topology_id
            self._build_device_pages()
        finally:
            self._restoring = False
        self.clear_result()

    def _validate(self, record):
        if self.topology_id == "T22":
            return validate_synchronous_buck_devices(record)
        from .multi_switch_losses import validate_switch_devices
        return validate_switch_devices(record, self.topology_id)

    def assess(self, result, record):
        if self.topology_id == "T22":
            return assess_synchronous_buck(result, record)
        from .multi_switch_losses import assess_switch_devices
        return assess_switch_devices(result, record)

    def _add_fields(self, form, fields, device, definitions, prefix=""):
        for name, label, kind in definitions:
            field = _RecordTextEdit() if name in _LONG_TEXT else QLineEdit()
            field.setMinimumWidth(170)
            field.setPlaceholderText("留空为未知" if kind == "number" else "")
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
        for key, _role in _ROLES[self.topology_id]:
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
        return self._validate(record)

    def restore(self, record):
        canonical = self._validate(record or {})
        self._restoring = True
        try:
            for key, device in canonical.items():
                self.enabled_devices[key].setChecked(device is not None)
                self.kind_combos[key].setCurrentIndex(self.kind_combos[key].findData((device or {}).get("data_kind", "datasheet")))
                for name, _label, _kind in _DEVICE_FIELDS:
                    value = (device or {}).get(name)
                    field = self.editors[key][name]
                    field.setText(format(value, ".17g") if isinstance(value, (float, int)) else value or "")
                    if isinstance(field, QLineEdit):field.setCursorPosition(0)
                switching = (device or {}).get("switching")
                self.switching_enabled[key].setChecked(switching is not None)
                for name, _label, _kind in _SWITCHING_FIELDS:
                    value = (switching or {}).get(name)
                    field = self.editors[key]["switching." + name]
                    field.setText(format(value, ".17g") if isinstance(value, (float, int)) else value or "")
                    if isinstance(field, QLineEdit):field.setCursorPosition(0)
        finally:
            self._restoring = False
        self.clear_result()

    def show_assessment(self, result):
        if result is None or result.topology_id != self.topology_id:
            self.clear_result()
            return
        try:
            assessment = self.assess(result, self.record())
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
        roles = _ROLES[self.topology_id]
        self.table.setRowCount(len(roles))
        self.table.setFixedHeight(65 + 30 * len(roles))
        details = []
        for row, (key, role) in enumerate(roles):
            item = assessment["devices"][key]
            values = [f"{key} · {role}", item.get("rds_at_temperature_ohm"), item.get("known_conduction_loss_w"),
                      item.get("eon_loss_w"), item.get("eoff_loss_w"), item.get("known_loss_subtotal_w")]
            for col, value in enumerate(values):
                cell = QTableWidgetItem(_display(value))
                cell.setToolTip(_display(value))
                self.table.setItem(row, col, cell)
            requirement = item.get("required_blocking_voltage_v")
            if requirement is not None:
                details.append(f"{key} 所需阻断额定 ≥ {_display(requirement)} V：{item.get('blocking_requirement_basis', '')}")
            note = item.get("commutation_note")
            if note:details.append(f"{key} 换流范围：{note}")
            missing = item.get("unknown_terms", [])
            violations = item.get("rating_violations", [])
            details.append(f"{key} 未知项：" + "；".join(map(str, missing)))
            if violations:details.append(f"{key} 额定警示：" + "；".join(map(str, violations)))
        self.details.setText("\n".join(details))

    def component_summary(self, key):
        if self.last_assessment is None or key not in self.last_assessment["devices"]:
            return "器件损耗请见开关数据手册页；未指定项保持未知，RMS覆盖整周期。"
        item = self.last_assessment["devices"][key]
        return (f"{key} 导通项 {_display(item.get('known_conduction_loss_w'))} W；"
                f"已知开关项 {_display(item.get('known_switching_loss_w'))} W；"
                "完整损耗与热/SOA未知。电流正负按所示支路参考，RMS覆盖整周期。")
