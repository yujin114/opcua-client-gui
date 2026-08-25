"""프로그램 실행 대시보드 — rx_opcua_adapter가 노출하는 Programs/* 노드를
나열하고, 각 프로그램의 Run 메서드를 호출한다.

rx_poc의 rx_opcua_adapter/include/rx/opcua_adapter/node_ids.hpp에 정의된
Programs(1900)/CncMachineTending(1910)/Run(1911) 노드와 대응한다 — 그쪽 노드
구성이 바뀌면 여기 _PROGRAMS도 같이 갱신해야 한다.

기존 OPC UA 연결(uaclient.py의 UaClient)을 그대로 재사용하며, 이 위젯을 위한
별도 연결은 만들지 않는다. Run 버튼은 mainwindow.py의 컨텍스트 메뉴 "Call"이
쓰는 것과 같은 asyncua.sync.call_method_full 경로로 메서드를 호출한다 — 다만
Run은 입력 인자가 없어서 CallMethodDialog를 띄우지 않고 바로 호출하고 결과를
인라인 라벨에 보여준다.
"""
from __future__ import annotations

import logging
from typing import TYPE_CHECKING

from PyQt6.QtWidgets import QHBoxLayout, QLabel, QPushButton, QVBoxLayout, QWidget

from asyncua import ua
from asyncua.sync import call_method_full

from uaclient.uaclient import UaClient

if TYPE_CHECKING:
    from uaclient.mainwindow import Window

LOGGER = logging.getLogger(__name__)

_NAMESPACE_INDEX = 1


def _short_summary(full: str) -> str:
    """도크 폭에 맞춘 요약 — job_id/run_id 같은 긴 식별자는 로그에만 남긴다."""
    if full.startswith("OK:"):
        tail = full.rsplit(" ", 1)[-1]
        return "OK" if not tail or tail == "OK:" else f"OK ({tail})"
    return full

# (표시 라벨, 프로그램 object의 numeric id, Run method의 numeric id).
_PROGRAMS: list[tuple[str, int, int]] = [
    ("CNC Machine Tending", 1910, 1911),
]


class ProgramsUI(QWidget):
    def __init__(self, window: "Window", uaclient: UaClient) -> None:
        super().__init__(window)
        self._window = window
        self.uaclient = uaclient
        self._status_labels: dict[int, QLabel] = {}

        layout = QVBoxLayout(self)
        for label, object_id, method_id in _PROGRAMS:
            row = QHBoxLayout()
            row.addWidget(QLabel(label, self))
            run_button = QPushButton("Run", self)
            run_button.clicked.connect(
                lambda _checked=False, o=object_id, m=method_id: self._run(o, m)
            )
            row.addWidget(run_button)
            status_label = QLabel("—", self)
            status_label.setWordWrap(True)
            self._status_labels[method_id] = status_label
            row.addWidget(status_label, stretch=1)
            layout.addLayout(row)
        layout.addStretch()

    def on_connected(self) -> None:
        """Window.connect() 성공 직후 호출 — 지금은 구독할 게 없어 상태만 초기화한다."""
        self.clear()

    def clear(self) -> None:
        for label in self._status_labels.values():
            label.setText("—")

    def _run(self, object_numeric_id: int, method_numeric_id: int) -> None:
        status_label = self._status_labels[method_numeric_id]
        status_label.setText("실행 중…")
        try:
            parent_node = self.uaclient.get_node(ua.NodeId(object_numeric_id, _NAMESPACE_INDEX))
            method_node = self.uaclient.get_node(ua.NodeId(method_numeric_id, _NAMESPACE_INDEX))
            result = call_method_full(parent_node, method_node)
            if result.OutputArguments:
                summary = str(result.OutputArguments[0])
            else:
                summary = str(result.StatusCode)
            LOGGER.info(
                "프로그램 결과 (object=%s method=%s): %s", object_numeric_id, method_numeric_id, summary
            )
        except Exception as error:
            LOGGER.exception(
                "프로그램 실행 실패 (object=%s method=%s)", object_numeric_id, method_numeric_id
            )
            summary = f"ERROR: {error}"
        status_label.setText(_short_summary(summary))
