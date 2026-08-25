"""블록 코딩 프로그램 빌더 — Jog/Blocks 단일 동작들을 순서대로 조합해서
하나씩 순차 실행한다.

각 "블록"은 이미 노출된 Jog/Blocks OPC UA Run 메서드(입력 인자 없음) 하나를
가리키거나, 순수 클라이언트 쪽 대기(Wait)다. 서버 쪽에 새 다단계 플랜을 즉석
생성하는 게 아니다 — SubmitJobIngressRequest가 런타임 인자를 실을 자리가
없다는 제약(jog_widget.py 문서 참고)은 여기서도 그대로라서, 이미 있는 단일
동작들을 GUI가 순서대로 호출하는 방식을 쓴다. 블록 하나하나가 독립된
Job(Put/Submit/Authorize/Start 사다리)이다.

Gripper Grasp는 gripper.grasp!의 precondition(part.pose_known?) 때문에 그
앞에 Vision Locate Part가 먼저 실행돼 있어야 한다 — vision이 없으면 어떤
provider도 그 fact를 채워주지 않는다.

Wait/네트워크 호출 사이에 메인 스레드를 막지 않도록 QTimer.singleShot으로
다음 스텝을 예약하는 상태 기계로 실행한다.

teach_widget.py에서 캡처한 타겟(MoveJ/MoveL)도 팔레트에 섞여 들어간다 — 이건
인자 없는 Run 메서드가 아니라 Teach(2300)의 파라미터 있는 메서드라서
BlockSpec이 아닌 TeachBlockSpec으로 표현하지만, 순차 실행 상태 기계 자체는
두 종류 블록에 대해 동일하게 동작한다.
"""
from __future__ import annotations

import json
import logging
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any

from PyQt6.QtCore import QSettings, QTimer
from PyQt6.QtWidgets import (
    QComboBox,
    QDoubleSpinBox,
    QHBoxLayout,
    QListWidget,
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


@dataclass(frozen=True)
class BlockSpec:
    label: str
    object_id: int
    method_id: int


# 팔레트 — object/method id는 rx_opcua_adapter의 node_ids.hpp와 대응한다.
# 그쪽 Jog(2000)/Blocks(2200) 노드 구성이 바뀌면 여기도 같이 갱신해야 한다.
_PALETTE: list[BlockSpec] = [
    BlockSpec("Vision Locate Part", 2210, 2211),
    BlockSpec("Gripper Grasp", 2220, 2221),
    BlockSpec("Gripper Release", 2230, 2231),
    BlockSpec("Jog Joint1 +", 2010, 2011),
    BlockSpec("Jog Joint1 −", 2020, 2021),
    BlockSpec("Jog Joint2 +", 2030, 2031),
    BlockSpec("Jog Joint2 −", 2040, 2041),
    BlockSpec("Jog Joint3 +", 2050, 2051),
    BlockSpec("Jog Joint3 −", 2060, 2061),
    BlockSpec("Jog Joint4 +", 2070, 2071),
    BlockSpec("Jog Joint4 −", 2080, 2081),
    BlockSpec("Jog Joint5 +", 2090, 2091),
    BlockSpec("Jog Joint5 −", 2100, 2101),
    BlockSpec("Jog Joint6 +", 2110, 2111),
    BlockSpec("Jog Joint6 −", 2120, 2121),
]
_PALETTE_BY_LABEL = {block.label: block for block in _PALETTE}

# teach_widget.py에서 캡처한 타겟 하나를 재생하기 위한 인자 묶음. 고정 팔레트의
# BlockSpec(object_id/method_id 하나, 인자 없음)과 달리 numeric 인자를 여러 개
# 실어야 해서 별도 모양을 쓴다 — object/method id는 Teach(2300)/
# MoveToJointTarget(2301)/MoveToCartesianTarget(2302)로 고정이라 kind로만
# 구분한다.
@dataclass(frozen=True)
class TeachBlockSpec:
    kind: str  # "joint" → MoveToJointTarget, "cartesian" → MoveToCartesianTarget
    joints: tuple[float, ...] = field(default_factory=tuple)
    translation: tuple[float, ...] = field(default_factory=tuple)
    rotation: tuple[float, ...] = field(default_factory=tuple)
    duration_s: float = 3.0


_TEACH_OBJECT_ID = 2300
_TEACH_MOVE_JOINT_METHOD_ID = 2301
_TEACH_MOVE_CARTESIAN_METHOD_ID = 2302
_TEACH_TOOL_FRAME_ID = "tool"
# teach_widget.py의 _DEFAULT_DURATION_S와 같은 잠정 기본값 — 듀레이션 선택
# UI는 두지 않기로 했다.
_TEACH_DEFAULT_DURATION_S = 3.0
# teach_widget.py가 캡처된 타겟을 저장하는 것과 같은 QSettings 키.
_TEACH_SETTINGS_KEY = "teach_targets"


def _load_teach_targets() -> list[dict[str, Any]]:
    """teach_widget.py의 _load_targets()와 같은 로직 — 별도 공용 모듈을 두지
    않고 이 파일에서 다시 구현한다(이 파일의 _short_summary 관례와 동일)."""
    raw = QSettings().value(_TEACH_SETTINGS_KEY, "")
    if not raw:
        return []
    try:
        data = json.loads(raw)
    except (TypeError, ValueError):
        LOGGER.exception("teach_targets 설정 파싱 실패 — 빈 목록으로 처리")
        return []
    if not isinstance(data, list):
        return []
    return data


_WAIT_LABEL = "Wait"

# 액션 블록 사이 최소 간격. Job 하나가 끝(IDLE_AT_TARGET 등)나기 전에 다음
# Job을 SubmitJob하면 Cell이 "RX-ACTION-NO-STARTABLE-JOB"으로 거부한다 —
# 딜레이 없이 바로 이어붙였을 때 실제로 이 거부가 재현됐다. 사람이 버튼을
# 손으로 누를 때 자연히 생기던 텀을 여기서 흉내낸다. Job 완료를 직접
# 폴링하는 게 아니라 고정 지연이라 여유 있게 잡는다.
_INTER_BLOCK_DELAY_MS = 2500


def _short_summary(full: str) -> str:
    if full.startswith("OK:"):
        tail = full.rsplit(" ", 1)[-1]
        return "OK" if not tail or tail == "OK:" else f"OK ({tail})"
    return full


class BlockProgramUI(QWidget):
    def __init__(self, window: "Window", uaclient: UaClient) -> None:
        super().__init__(window)
        self._window = window
        self.uaclient = uaclient
        # (블록 라벨, 대기 초 — 동작 블록이면 None) 순서 목록. 실행은 이 목록을
        # 그대로 앞에서부터 재생한다.
        self._sequence: list[tuple[str, float | None]] = []
        self._run_index = 0
        self._running = False
        # 캡처된 teach 타겟(라벨 → TeachBlockSpec) — _repopulate_palette_combo()가
        # 채운다. 세션 중 새로 캡처된 타겟도 반영되도록 on_connected()마다 다시 채운다.
        self._teach_by_label: dict[str, TeachBlockSpec] = {}

        layout = QVBoxLayout(self)

        palette_row = QHBoxLayout()
        self._palette_combo = QComboBox(self)
        # _repopulate_palette_combo()가 끝에서 _wait_spin의 가시성을 건드리므로,
        # 먼저 만들어 둔다(레이아웃에 넣는 순서와는 별개).
        self._wait_spin = QDoubleSpinBox(self)
        self._wait_spin.setRange(0.1, 60.0)
        self._wait_spin.setValue(1.0)
        self._wait_spin.setSuffix(" s")
        self._wait_spin.setVisible(False)

        self._repopulate_palette_combo()
        palette_row.addWidget(self._palette_combo, stretch=1)
        palette_row.addWidget(self._wait_spin)
        self._palette_combo.currentTextChanged.connect(
            lambda text: self._wait_spin.setVisible(text == _WAIT_LABEL)
        )

        add_button = QPushButton("+ 추가", self)
        add_button.clicked.connect(self._add_block)
        palette_row.addWidget(add_button)
        layout.addLayout(palette_row)

        self._sequence_list = QListWidget(self)
        layout.addWidget(self._sequence_list, stretch=1)

        edit_row = QHBoxLayout()
        up_button = QPushButton("▲", self)
        up_button.clicked.connect(self._move_up)
        edit_row.addWidget(up_button)
        down_button = QPushButton("▼", self)
        down_button.clicked.connect(self._move_down)
        edit_row.addWidget(down_button)
        remove_button = QPushButton("삭제", self)
        remove_button.clicked.connect(self._remove_selected)
        edit_row.addWidget(remove_button)
        edit_row.addStretch()
        self._run_button = QPushButton("▶ 실행", self)
        self._run_button.clicked.connect(self._start_run)
        edit_row.addWidget(self._run_button)
        layout.addLayout(edit_row)

        self._log = QPlainTextEdit(self)
        self._log.setReadOnly(True)
        self._log.setMaximumBlockCount(200)
        layout.addWidget(self._log, stretch=1)

    def on_connected(self) -> None:
        """Window.connect() 성공 직후 호출 — 편집 중이던 시퀀스는 유지한다.
        팔레트의 teach 타겟 부분만 다시 읽어서, 이전 세션이나 이번 세션 중에
        teach_widget.py에서 새로 캡처된 타겟도 반영한다."""
        self._repopulate_palette_combo()

    def clear(self) -> None:
        """연결 해제 시에도 편집 중이던 시퀀스/로그는 지우지 않는다."""

    # ---- 팔레트 ----

    def _repopulate_palette_combo(self) -> None:
        """고정 팔레트 + 현재 캡처된 teach 타겟으로 콤보를 다시 채운다."""
        current_text = self._palette_combo.currentText()
        self._palette_combo.blockSignals(True)
        self._palette_combo.clear()
        for block in _PALETTE:
            self._palette_combo.addItem(block.label)

        self._teach_by_label = {}
        for target in _load_teach_targets():
            name = target.get("name")
            if not name:
                continue
            try:
                joints = tuple(float(v) for v in target["joints"])
                translation = tuple(float(v) for v in target["translation"])
                rotation = tuple(float(v) for v in target["rotation"])
            except (KeyError, TypeError, ValueError):
                LOGGER.warning("teach_targets 항목 형식 오류 — 건너뜀 (%s)", name)
                continue
            movej_label = f"{name} (MoveJ)"
            movel_label = f"{name} (MoveL)"
            self._teach_by_label[movej_label] = TeachBlockSpec(
                kind="joint", joints=joints, duration_s=_TEACH_DEFAULT_DURATION_S
            )
            self._teach_by_label[movel_label] = TeachBlockSpec(
                kind="cartesian",
                translation=translation,
                rotation=rotation,
                duration_s=_TEACH_DEFAULT_DURATION_S,
            )
            self._palette_combo.addItem(movej_label)
            self._palette_combo.addItem(movel_label)

        self._palette_combo.addItem(_WAIT_LABEL)
        restored_index = self._palette_combo.findText(current_text)
        self._palette_combo.setCurrentIndex(restored_index if restored_index >= 0 else 0)
        self._palette_combo.blockSignals(False)
        self._wait_spin.setVisible(self._palette_combo.currentText() == _WAIT_LABEL)

    # ---- 시퀀스 편집 ----

    def _add_block(self) -> None:
        label = self._palette_combo.currentText()
        if label == _WAIT_LABEL:
            seconds = self._wait_spin.value()
            self._sequence.append((f"Wait {seconds:.1f}s", seconds))
        else:
            self._sequence.append((label, None))
        self._refresh_list()

    def _move_up(self) -> None:
        row = self._sequence_list.currentRow()
        if row <= 0:
            return
        self._sequence[row - 1], self._sequence[row] = self._sequence[row], self._sequence[row - 1]
        self._refresh_list()
        self._sequence_list.setCurrentRow(row - 1)

    def _move_down(self) -> None:
        row = self._sequence_list.currentRow()
        if row < 0 or row >= len(self._sequence) - 1:
            return
        self._sequence[row + 1], self._sequence[row] = self._sequence[row], self._sequence[row + 1]
        self._refresh_list()
        self._sequence_list.setCurrentRow(row + 1)

    def _remove_selected(self) -> None:
        row = self._sequence_list.currentRow()
        if row < 0:
            return
        del self._sequence[row]
        self._refresh_list()

    def _refresh_list(self) -> None:
        self._sequence_list.clear()
        for label, _seconds in self._sequence:
            self._sequence_list.addItem(label)

    # ---- 순차 실행 ----

    def _start_run(self) -> None:
        if self._running or not self._sequence:
            return
        self._running = True
        self._run_button.setEnabled(False)
        self._log.appendPlainText("=== 실행 시작 ===")
        self._run_index = 0
        self._run_next_block()

    def _run_next_block(self) -> None:
        if self._run_index >= len(self._sequence):
            self._log.appendPlainText("=== 실행 완료 ===")
            self._running = False
            self._run_button.setEnabled(True)
            return

        label, wait_seconds = self._sequence[self._run_index]
        self._run_index += 1

        if wait_seconds is not None:
            self._log.appendPlainText(f"{label} …")
            QTimer.singleShot(int(wait_seconds * 1000), self._run_next_block)
            return

        block = _PALETTE_BY_LABEL.get(label)
        teach_block = self._teach_by_label.get(label)
        if block is None and teach_block is None:
            self._log.appendPlainText(f"{label}: ERROR 알 수 없는 블록")
            self._stop_on_error()
            return

        try:
            if teach_block is not None:
                parent_node = self.uaclient.get_node(ua.NodeId(_TEACH_OBJECT_ID, _NAMESPACE_INDEX))
                if teach_block.kind == "joint":
                    method_node = self.uaclient.get_node(
                        ua.NodeId(_TEACH_MOVE_JOINT_METHOD_ID, _NAMESPACE_INDEX)
                    )
                    result = call_method_full(
                        parent_node, method_node, *teach_block.joints, teach_block.duration_s
                    )
                else:
                    method_node = self.uaclient.get_node(
                        ua.NodeId(_TEACH_MOVE_CARTESIAN_METHOD_ID, _NAMESPACE_INDEX)
                    )
                    result = call_method_full(
                        parent_node,
                        method_node,
                        _TEACH_TOOL_FRAME_ID,
                        *teach_block.translation,
                        *teach_block.rotation,
                        teach_block.duration_s,
                    )
            else:
                assert block is not None
                parent_node = self.uaclient.get_node(ua.NodeId(block.object_id, _NAMESPACE_INDEX))
                method_node = self.uaclient.get_node(ua.NodeId(block.method_id, _NAMESPACE_INDEX))
                result = call_method_full(parent_node, method_node)
            summary = (
                str(result.OutputArguments[0]) if result.OutputArguments else str(result.StatusCode)
            )
            LOGGER.info("블록 결과 (%s): %s", label, summary)
        except Exception as error:
            LOGGER.exception("블록 실행 실패 (%s)", label)
            self._log.appendPlainText(f"{label}: ERROR {error}")
            self._stop_on_error()
            return

        self._log.appendPlainText(f"{label}: {_short_summary(summary)}")
        QTimer.singleShot(_INTER_BLOCK_DELAY_MS, self._run_next_block)

    def _stop_on_error(self) -> None:
        self._log.appendPlainText("=== 오류로 중단 ===")
        self._running = False
        self._run_button.setEnabled(True)
