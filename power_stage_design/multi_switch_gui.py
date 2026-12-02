"""Shared independent-device editor for the additional multi-switch stages."""
from .synchronous_buck_gui import SynchronousBuckDeviceWidget


class MultiSwitchDeviceWidget(SynchronousBuckDeviceWidget):
    def __init__(self, parent=None):
        super().__init__(parent, topology_id="T23")
