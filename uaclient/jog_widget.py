"""조그 대시보드 — rx_opcua_adapter가 노출하는 Jog/* 노드를 나열하고, 각
조인트의 −/+ Run 메서드를 호출한다.

rx_poc의 rx_opcua_adapter/include/rx/opcua_adapter/node_ids.hpp에 정의된
Jog(2000) 아래 Joint{1..6}{Pos,Neg} 노드와 대응한다 — 그쪽 노드 구성이 바뀌면
여기 _JOG_JOINTS도 같이 갱신해야 한다. 조인트당 한 줄에 −/+ 버튼을 나란히
두고, 결과 라벨은 두 버튼이 공유한다.

각 스텝은 고정된 작은 각도(현재위치 기준 상대 이동)만 움직인다 — 델타 값은
SubmitJobIngressRequest에 실을 자리가 없어서 런타임 인자로 넘길 수 없고,
rx_poc 쪽의 jog_<joint>_<dir>.plan.yaml에 고정값으로 박혀 있다. 그래서 이
버튼들은 Program 기능과 완전히 같은 패턴(program_widget.py)을 쓴다 — 입력
인자 없는 OPC UA 메서드 호출, CallMethodDialog 없이 바로 실행하고 결과를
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


# (표시 라벨, − object id, − method id, + object id, + method id).
_JOG_JOINTS: list[tuple[str, int, int, int, int]] = [
    ("Joint 1", 2020, 2021, 2010, 2011),
    ("Joint 2", 2040, 2041, 2030, 2031),
    ("Joint 3", 2060, 2061, 2050, 2051),
    ("Joint 4", 2080, 2081, 2070, 2071),
    ("Joint 5", 2100, 2101, 2090, 2091),
    ("Joint 6", 2120, 2121, 2110, 2111),
]


class JogUI(QWidget):
    def __init__(self, window: "Window", uaclient: UaClient) -> None:
        super().__init__(window)
        self._window = window
        self.uaclient = uaclient
        self._status_labels: dict[str, QLabel] = {}

        layout = QVBoxLayout(self)
        for joint_label, neg_object, neg_method, pos_object, pos_method in _JOG_JOINTS:
            row = QHBoxLayout()
            row.addWidget(QLabel(joint_label, self))

            neg_button = QPushButton("−", self)
            neg_button.clicked.connect(
                lambda _checked=False, o=neg_object, m=neg_method, j=joint_label: self._run(o, m, j)
            )
            row.addWidget(neg_button)

            pos_button = QPushButton("+", self)
            pos_button.clicked.connect(
                lambda _checked=False, o=pos_object, m=pos_method, j=joint_label: self._run(o, m, j)
            )
            row.addWidget(pos_button)

            status_label = QLabel("—", self)
            status_label.setWordWrap(True)
            self._status_labels[joint_label] = status_label
            row.addWidget(status_label, stretch=1)
            layout.addLayout(row)
        layout.addStretch()

    def on_connected(self) -> None:
        """Window.connect() 성공 직후 호출 — 지금은 구독할 게 없어 상태만 초기화한다."""
        self.clear()

    def clear(self) -> None:
        for label in self._status_labels.values():
            label.setText("—")

    def _run(self, object_numeric_id: int, method_numeric_id: int, joint_label: str) -> None:
        status_label = self._status_labels[joint_label]
        status_label.setText("이동 중…")
        try:
            parent_node = self.uaclient.get_node(ua.NodeId(object_numeric_id, _NAMESPACE_INDEX))
            method_node = self.uaclient.get_node(ua.NodeId(method_numeric_id, _NAMESPACE_INDEX))
            result = call_method_full(parent_node, method_node)
            if result.OutputArguments:
                summary = str(result.OutputArguments[0])
            else:
                summary = str(result.StatusCode)
            LOGGER.info(
                "조그 결과 (object=%s method=%s): %s", object_numeric_id, method_numeric_id, summary
            )
        except Exception as error:
            LOGGER.exception(
                "조그 실행 실패 (object=%s method=%s)", object_numeric_id, method_numeric_id
            )
            summary = f"ERROR: {error}"
        status_label.setText(_short_summary(summary))
