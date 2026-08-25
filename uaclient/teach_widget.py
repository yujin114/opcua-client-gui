"""티치 패널 — 조그로 이동시킨 로봇 위치를 캡처해서 이름 붙여 저장하고,
MoveJ/MoveL 방식으로 재생한다.

rx_poc의 rx_opcua_adapter/include/rx/opcua_adapter/node_ids.hpp에 정의된
Joint1..6(1551..1556)/TranslationX..Z(1561..1563)/Rotation0..8(1564..1572)
읽기전용 변수와 Teach(2300)/MoveToJointTarget(2301)/MoveToCartesianTarget(2302)
메서드에 대응한다 — 그쪽 노드 구성이 바뀌면 여기 상수들도 같이 갱신해야
한다. 이 변수 노드들은 Method가 아니라 그냥 get_value()로 읽는 값이다.

기존 OPC UA 연결(uaclient.py의 UaClient)을 그대로 재사용하며, 이 위젯을 위한
별도 연결은 만들지 않는다. 실시간 표시는 datachange 구독이 아니라 1초
간격 폴링으로 구현한다 — 이 9개 변수 노드는 셀 상태 노드들과 달리 구독
대상으로 설계되지 않았다.

캡처된 타겟은 사용자가 직접 만든 데이터라 QSettings에 JSON 문자열로
영속화한다(중첩 dict 리스트라 QSettings의 네이티브 리스트 처리는 쓸 수
없다). block_program_widget.py도 같은 키를 읽어 팔레트에 반영하지만,
그쪽과 이 파일 사이에 별도 공용 모듈을 두지 않고 로드 헬퍼를 각자
중복 구현한다 — 기존 코드베이스가 _short_summary를 파일마다 중복해 두는
것과 같은 관례를 따른다.
"""
from __future__ import annotations

import json
import logging
from datetime import datetime, timezone
from typing import TYPE_CHECKING, Any

from PyQt6.QtCore import QSettings, QTimer
from PyQt6.QtWidgets import (
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from asyncua import ua
from asyncua.sync import call_method_full

from uaclient.uaclient import UaClient

if TYPE_CHECKING:
    from uaclient.mainwindow import Window

LOGGER = logging.getLogger(__name__)

_NAMESPACE_INDEX = 1

# 실시간 표시 폴링 주기 — C++ 쪽 CELL_POLL_INTERVAL(1s)과 맞춘다. 그보다
# 빨리 읽어봤자 새 값이 없다.
_POLL_INTERVAL_MS = 1000

# 아그리게이터의 CELL_POLL_INTERVAL(1s)의 3배 — 그 사이 SourceTimestamp가
# 한 번도 안 갱신됐으면 텔레메트리 채널이 아예 연결 안 된 것으로 본다.
# robot_view_widget.py도 같은 값을 쓴다(같은 텔레메트리 채널을 보는 것이므로).
_LIVE_THRESHOLD_S = 3.0

# MoveJ/MoveL 재생 시 쓰는 이동 시간 — 듀레이션 선택 UI는 두지 않기로 했으므로
# 잠정 기본값을 하드코딩한다(실제 튜닝값은 C++ 쪽이 안정화된 뒤 조정).
_DEFAULT_DURATION_S = 3.0

# MoveToCartesianTarget의 FrameId — 로봇 모델이 정의하는 유일한 tool 프레임.
_TOOL_FRAME_ID = "tool"

_TEACH_OBJECT_ID = 2300
_MOVE_JOINT_METHOD_ID = 2301
_MOVE_CARTESIAN_METHOD_ID = 2302

# (표시 라벨, numeric id) — 조인트 각도(rad).
_JOINT_FIELDS: list[tuple[str, int]] = [
    ("Joint 1", 1551),
    ("Joint 2", 1552),
    ("Joint 3", 1553),
    ("Joint 4", 1554),
    ("Joint 5", 1555),
    ("Joint 6", 1556),
]
# (표시 라벨, numeric id) — TCP 위치(m). 회전은 사람이 보기엔 너무 소란스러워
# 표시하지 않지만, 캡처할 때는 여전히 읽어서 저장한다.
_TRANSLATION_FIELDS: list[tuple[str, int]] = [
    ("TCP X", 1561),
    ("TCP Y", 1562),
    ("TCP Z", 1563),
]
_ROTATION_IDS: list[int] = [1564, 1565, 1566, 1567, 1568, 1569, 1570, 1571, 1572]

_JOINT_IDS = [numeric_id for _label, numeric_id in _JOINT_FIELDS]
_TRANSLATION_IDS = [numeric_id for _label, numeric_id in _TRANSLATION_FIELDS]

# QSettings에 캡처된 타겟 목록(JSON 문자열)을 저장하는 키.
# block_program_widget.py의 _load_teach_targets()도 같은 키를 읽는다.
_SETTINGS_KEY = "teach_targets"


def _short_summary(full: str) -> str:
    """도크 폭에 맞춘 요약 — job_id/run_id 같은 긴 식별자는 로그에만 남긴다."""
    if full.startswith("OK:"):
        tail = full.rsplit(" ", 1)[-1]
        return "OK" if not tail or tail == "OK:" else f"OK ({tail})"
    return full


def _load_targets(settings: QSettings) -> list[dict[str, Any]]:
    raw = settings.value(_SETTINGS_KEY, "")
    if not raw:
        return []
    try:
        data = json.loads(raw)
    except (TypeError, ValueError):
        LOGGER.exception("teach_targets 설정 파싱 실패 — 빈 목록으로 시작")
        return []
    if not isinstance(data, list):
        return []
    return data


class TeachUI(QWidget):
    def __init__(self, window: "Window", uaclient: UaClient) -> None:
        super().__init__(window)
        self._window = window
        self.uaclient = uaclient
        self.settings = QSettings()
        self._targets: list[dict[str, Any]] = _load_targets(self.settings)

        self._live_labels: dict[int, QLabel] = {}
        self._poll_timer = QTimer(self)
        self._poll_timer.setInterval(_POLL_INTERVAL_MS)
        self._poll_timer.timeout.connect(self._poll_live_values)

        layout = QVBoxLayout(self)

        self._live_status_label = QLabel("텔레메트리 없음", self)
        layout.addWidget(self._live_status_label)

        live_form = QFormLayout()
        for label, numeric_id in _JOINT_FIELDS + _TRANSLATION_FIELDS:
            value_label = QLabel("—", self)
            self._live_labels[numeric_id] = value_label
            live_form.addRow(f"{label}:", value_label)
        layout.addLayout(live_form)

        capture_row = QHBoxLayout()
        self._name_edit = QLineEdit(self)
        self._name_edit.setPlaceholderText("타겟 이름")
        capture_row.addWidget(self._name_edit, stretch=1)
        capture_button = QPushButton("캡처", self)
        capture_button.clicked.connect(self._on_capture)
        capture_row.addWidget(capture_button)
        layout.addLayout(capture_row)

        self._list_widget = QListWidget(self)
        layout.addWidget(self._list_widget, stretch=1)

        action_row = QHBoxLayout()
        movej_button = QPushButton("MoveJ로 실행", self)
        movej_button.clicked.connect(self._run_movej)
        action_row.addWidget(movej_button)
        movel_button = QPushButton("MoveL로 실행", self)
        movel_button.clicked.connect(self._run_movel)
        action_row.addWidget(movel_button)
        delete_button = QPushButton("삭제", self)
        delete_button.clicked.connect(self._remove_selected)
        action_row.addWidget(delete_button)
        layout.addLayout(action_row)

        self._log = QPlainTextEdit(self)
        self._log.setReadOnly(True)
        self._log.setMaximumBlockCount(200)
        layout.addWidget(self._log, stretch=1)

        self._refresh_list()

    def on_connected(self) -> None:
        """Window.connect() 성공 직후 호출 — 실시간 표시 폴링을 시작한다.
        캡처된 타겟은 사용자가 만든 데이터라 여기서 지우지 않는다
        (block_program_widget.py의 시퀀스/로그와 같은 취급)."""
        self._poll_timer.start()
        self._poll_live_values()

    def clear(self) -> None:
        """연결 해제 시 폴링만 멈추고 표시값을 초기화한다 — 캡처된 타겟과
        로그는 지우지 않는다."""
        self._poll_timer.stop()
        for value_label in self._live_labels.values():
            value_label.setText("—")
        self._live_status_label.setText("텔레메트리 없음")

    # ---- 실시간 표시 ----

    def _read(self, numeric_id: int) -> float:
        node = self.uaclient.get_node(ua.NodeId(numeric_id, _NAMESPACE_INDEX))
        return float(node.get_value())

    def _poll_live_values(self) -> None:
        # get_value() 대신 read_data_value()로 SourceTimestamp까지 받는다 —
        # 아그리게이터(apply_telemetry_snapshot, aggregator.cpp)는 텔레메트리
        # 채널이 실제로 붙어있을 때만 이 노드들을 write하므로, 값 자체(0.0일
        # 수도 있는)와는 별개로 타임스탬프가 최근에 갱신됐는지를 봐야
        # "로봇이 0도에 서있다"와 "그냥 연결이 안 됐다"를 구분할 수 있다.
        # robot_view_widget.py의 _poll_pose()와 같은 판단 기준을 쓴다.
        newest_source_time: datetime | None = None
        for numeric_id in _JOINT_IDS + _TRANSLATION_IDS:
            value_label = self._live_labels[numeric_id]
            try:
                node = self.uaclient.get_node(ua.NodeId(numeric_id, _NAMESPACE_INDEX))
                data_value = node.read_data_value()
            except Exception:
                # 이 노드들이 없는 서버(테스트 서버, 구버전 aggregator 등)에
                # 붙었을 때도 패널이 죽으면 안 된다 — 자리 표시자만 남긴다.
                LOGGER.exception("실시간 값 읽기 실패 (id=%s)", numeric_id)
                value_label.setText("—")
                continue
            value_label.setText(f"{float(data_value.Value.Value):.4f}")
            source_time = data_value.SourceTimestamp
            if source_time is not None and (
                newest_source_time is None or source_time > newest_source_time
            ):
                newest_source_time = source_time

        live = False
        if newest_source_time is not None:
            if newest_source_time.tzinfo is None:
                newest_source_time = newest_source_time.replace(tzinfo=timezone.utc)
            age_s = (datetime.now(timezone.utc) - newest_source_time).total_seconds()
            live = 0 <= age_s < _LIVE_THRESHOLD_S
        self._live_status_label.setText("라이브" if live else "텔레메트리 없음")

    # ---- 캡처 ----

    def _on_capture(self) -> None:
        name = self._name_edit.text().strip()
        if not name:
            QMessageBox.warning(self, "캡처 실패", "이름을 입력하세요.")
            return
        if any(target["name"] == name for target in self._targets):
            QMessageBox.warning(self, "캡처 실패", f"이미 같은 이름의 타겟이 있습니다: {name}")
            return

        try:
            joints = [self._read(numeric_id) for numeric_id in _JOINT_IDS]
            translation = [self._read(numeric_id) for numeric_id in _TRANSLATION_IDS]
            rotation = [self._read(numeric_id) for numeric_id in _ROTATION_IDS]
        except Exception as error:
            # 부분적으로만 읽힌 캡처는 절대 저장하지 않는다.
            LOGGER.exception("캡처 실패 — 현재 위치를 읽지 못함")
            QMessageBox.warning(self, "캡처 실패", f"현재 위치를 읽지 못했습니다: {error}")
            return

        self._targets.append(
            {"name": name, "joints": joints, "translation": translation, "rotation": rotation}
        )
        self._save_targets()
        self._refresh_list()
        self._name_edit.clear()

    def _save_targets(self) -> None:
        self.settings.setValue(_SETTINGS_KEY, json.dumps(self._targets))
        # block_program_widget.py가 별도 QSettings 인스턴스로 즉시 다시 읽으므로
        # (연결 시마다 팔레트를 다시 채움), 다음 30초 자동 flush를 기다리지 않고
        # 여기서 바로 디스크에 쓴다.
        self.settings.sync()

    def _refresh_list(self) -> None:
        self._list_widget.clear()
        for target in self._targets:
            self._list_widget.addItem(target["name"])

    def _selected_target(self) -> dict[str, Any] | None:
        row = self._list_widget.currentRow()
        if row < 0:
            return None
        return self._targets[row]

    def _remove_selected(self) -> None:
        row = self._list_widget.currentRow()
        if row < 0:
            return
        del self._targets[row]
        self._save_targets()
        self._refresh_list()

    # ---- 재생 ----

    def _run_movej(self) -> None:
        target = self._selected_target()
        if target is None:
            return
        name = target["name"]
        self._log.appendPlainText(f"{name}: MoveJ 실행 중…")
        try:
            parent_node = self.uaclient.get_node(ua.NodeId(_TEACH_OBJECT_ID, _NAMESPACE_INDEX))
            method_node = self.uaclient.get_node(ua.NodeId(_MOVE_JOINT_METHOD_ID, _NAMESPACE_INDEX))
            result = call_method_full(parent_node, method_node, *target["joints"], _DEFAULT_DURATION_S)
            summary = (
                str(result.OutputArguments[0]) if result.OutputArguments else str(result.StatusCode)
            )
            LOGGER.info("MoveJ 결과 (%s): %s", name, summary)
        except Exception as error:
            LOGGER.exception("MoveJ 실행 실패 (%s)", name)
            summary = f"ERROR: {error}"
        self._log.appendPlainText(f"{name} MoveJ: {_short_summary(summary)}")

    def _run_movel(self) -> None:
        target = self._selected_target()
        if target is None:
            return
        name = target["name"]
        self._log.appendPlainText(f"{name}: MoveL 실행 중…")
        try:
            parent_node = self.uaclient.get_node(ua.NodeId(_TEACH_OBJECT_ID, _NAMESPACE_INDEX))
            method_node = self.uaclient.get_node(
                ua.NodeId(_MOVE_CARTESIAN_METHOD_ID, _NAMESPACE_INDEX)
            )
            result = call_method_full(
                parent_node,
                method_node,
                _TOOL_FRAME_ID,
                *target["translation"],
                *target["rotation"],
                _DEFAULT_DURATION_S,
            )
            summary = (
                str(result.OutputArguments[0]) if result.OutputArguments else str(result.StatusCode)
            )
            LOGGER.info("MoveL 결과 (%s): %s", name, summary)
        except Exception as error:
            LOGGER.exception("MoveL 실행 실패 (%s)", name)
            summary = f"ERROR: {error}"
        self._log.appendPlainText(f"{name} MoveL: {_short_summary(summary)}")
