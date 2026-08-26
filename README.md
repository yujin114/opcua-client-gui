# opcua-client

Simple OPC-UA GUI client built on [asyncua](https://github.com/FreeOpcUa/opcua-asyncio)
and PyQt6.

This is a fork of [FreeOpcUa/opcua-client-gui](https://github.com/FreeOpcUa/opcua-client-gui)
(GPLv3, see [LICENSE](LICENSE)), maintained here for ROBOTIS-move's `rx_poc` project.

![Screenshot](/screenshot.png?raw=true "Screenshot")

PRs welcome for any wished improvements.

## Features

- Connect / disconnect, with automatic reconnect when the transport drops:
  views grey out and a status-bar banner is shown while the supervisor
  re-establishes the session.
- Browse the address space with per-node-type icons.
- Show attributes and references for the selected node.
- Subscribe to variable data changes and to events.
- Write variable values.
- GUI for application certificates and per-server security mode / policy.
- Call methods (with dialog).
- Live-plot subscribed variables (pyqtgraph).
- Persist connection history, the last-browsed node per server, and window
  layout via `QSettings`.
- Context menu with handy helpers: copy NodeId, or copy the full browse path
  so you can paste it into your own code:
  `client.nodes.root.get_child(['0:Objects', '2:MyNode'])`.
- **Cell Status dock** (`rx_poc` fork addition) — reuses the existing OPC UA
  subscription mechanism, no separate connection. When the connected server
  exposes the `rx_opcua_adapter` RX Cell01 nodes (namespace 1: Health, Task,
  Runtime seq, Operation state/id, Invocations, Effects, Alarms, Evidence
  mode), the dock subscribes to them automatically and shows each as a
  color-coded badge (teal = OK, amber = warning, red = fault). Against a
  plain OPC UA server the badges just stay empty — it's not treated as an
  error.

## Usage

1. **Connect** — type an endpoint URL (e.g.
   `opc.tcp://localhost:4840/freeopcua/server/`) in the address bar and click
   **Connect** (or `Actions > Connect`). Previously used addresses are kept
   in the dropdown. If the connection drops, the client auto-reconnects;
   views grey out and a status-bar banner shows progress in the meantime.
2. **Browse** the address space in the tree on the left; selecting a node
   updates the **Attributes** and **References** docks on the right.
3. **Read / write values** from the Attributes dock — edit the `Value` field
   and press Enter to write.
4. **Subscribe** to a variable's data changes or to events from the node's
   context menu (or the corresponding toolbar actions); live updates land in
   the **Subscriptions** / **Events** docks. Right-click a subscribed
   variable and choose **Add to Graph** to live-plot it.
5. **Call methods** via the node's context menu (`Call`), which opens a
   dialog for input arguments and shows the output.
6. **Security** — configure the client's application certificate under
   `Settings > Client Application Certificate`, and set the security
   mode/policy and user credentials per server in the connection dialog
   before connecting.
7. **Cell Status dock** — populates automatically once connected to an
   `rx_opcua_adapter`-backed server; nothing to configure. See Features
   below for what each badge means.
8. Toggle dark mode from `Settings > Dark Mode` (restart required).

## Install

PyQt6 is required. Python 3.14 or newer.

```
pip install opcua-client
opcua-client
```

`pip install opcua-client --upgrade` to update.

## Development

The project uses [`uv`](https://docs.astral.sh/uv/) for environment and build
management.

```
uv sync             # install deps + dev tools into .venv
uv run python app.py
uv run python tests.py           # integration tests need a free port
uv run mypy uaclient uawidgets   # type check
```

After editing any `.ui` or `.qrc` source, run `make` to regenerate
`uaclient/*_ui.py`, `uaclient/theme/breeze_resources.py`, and
`uawidgets/resources.py`. Targets:

- `make` — regenerate UI / resource Python from Qt sources.
- `make run` — launch the GUI.
- `make edit` — open the main `.ui` in Qt Creator.

Cutting a release:

```
uv run python release.py    # bumps pyproject.toml, tags, uv build, uv publish
```

`asyncua` is currently consumed via a local path source
(`[tool.uv.sources] asyncua = { path = "../opcua-asyncio", editable = true }`)
because the 2.x line is still in pre-release. Drop the source entry once
`asyncua>=2.0` is on PyPI.

## RX Cell 연결 (rx_poc 포크 추가 사항)

`rx-opcua-aggregator`가 `docker-compose.yml`에서 `4840:4840`으로 모든
인터페이스에 열려 있으므로, 별도 설정 없이 주소창에
`opc.tcp://<이 머신의 LAN IP>:4840/LaserCell`을 입력하면 다른 노트북에서도
접속된다. 방화벽에서 4840/tcp만 허용하면 된다.

### 로컬 개발 스택 기동 (Isaac Sim 검증용)

`rx-platform` 컨테이너 안에서, 이 순서로 기동한다 — provider가 먼저 떠서
브릿지에 연결된 뒤에 runtime을, runtime이 뜬 뒤에 aggregator를 띄워야 한다.
`--store`는 매번 새 이름(`teachN.db`)을 쓰는 걸 권장 — 같은 store를 재사용하면
아그리게이터 pid가 우연히 재사용될 때 job_id가 충돌해서
`RX-COMMAND-RECEIPT-DIAGNOSTIC-UNMAPPED`로 실패할 수 있다.

```bash
# 1) 컨테이너 안, /opt/rx/src 에서 — store 프로비저닝(최초 1회, store당)
/opt/rx/stage/bin/rx-cell-runtime provision \
  --store /tmp/teachN.db --cell cell-1 --stream stream-1 \
  --profile-digest 966b8717219658580f62af3f4771c99750dc5f34cca6b2b3d044a5d55dc05d0e \
  --schema-digest schema-v1

# 2) provider — --bridge는 omy_bridge가 듣는 곳. 로컬 Isaac Sim 테스트면
#    cyclo_jazzy 컨테이너가 아니라 도커 브리지 게이트웨이 IP로 잡아야 한다
#    (docker inspect rx-platform으로 확인, 보통 172.18.0.1)
#    --at-target-rad는 Isaac Sim 전용 옵션(아래 "알려진 제약" 참고) — 실물에는
#    절대 붙이지 않는다.
/opt/rx/stage/bin/rx-omy-provider-host \
  --socket /tmp/teach-provider3.sock --store /tmp/omy-providerN.db \
  --bridge 172.18.0.1:7601 --dispatch --telemetry-socket /tmp/omy-telemetry.sock \
  --at-target-rad 0.01

# 3) runtime
/opt/rx/stage/bin/rx-cell-runtime start \
  --store /tmp/teachN.db --socket /tmp/teach-command3.sock \
  --cell cell-1 --stream stream-1 \
  --catalog contracts/catalog --profile tests/profiles/teach_min.machine_profile.yaml \
  --provider-socket /tmp/teach-provider3.sock

# 4) aggregator — 이제 opc.tcp://127.0.0.1:4840/LaserCell 로 접속 가능
/opt/rx/stage/bin/rx-opcua-aggregator \
  /tmp/teachN.db /tmp/teachN-adapter.txt /tmp/teachN-invocation.txt \
  cell-1 /tmp/teach-command3.sock /tmp/omy-telemetry.sock
```

Isaac Sim 쪽(별도 컨테이너 3개, 순서대로):

```bash
# aw_ws 컨테이너: Isaac Sim
./third_party/IsaacLab/isaaclab.sh -p scripts/omy_cell_demo.py \
  --grasp friction --control rx --rx-localhost --headless

# cyclo_jazzy 컨테이너: pendant_sim(가짜 ros2_control) + omy_bridge
export PENDANT_RMW_IMPLEMENTATION=rmw_cyclonedds_cpp
ros2 launch pendant_sim isaac.launch.py
ros2 run omy_bridge omy_bridge 0.0.0.0 7601

# 필요하면 RViz로 눈으로 확인 (rx_poc/install/setup.bash 소싱 필수 —
# 안 하면 메시 로드 실패로 "Errors loading geometry"가 뜬다)
source install/setup.bash && ros2 run rviz2 rviz2 \
  -d install/open_manipulator_description/share/open_manipulator_description/rviz/open_manipulator.rviz
```

모션 도어가 처음엔 INHIBITED로 닫혀 있어서 Jog를 눌러도 아무 반응이 없을 수
있다 — `rx-omy-cell --host <bridge-ip> --port 7601 --servo on --dispatch`로
한 번 열어줘야 한다 (`device.permit_motion!`).

### job이 fault 났을 때 (RECOVERY_REQUIRED)

Jog/Program 실행 중 job 하나가 실패하면(아래 "알려진 제약"의 Isaac Sim
트래젝토리 미실행처럼) 해당 Cell의 run이 `RECOVERY_REQUIRED`로 잠기고, 그
뒤로는 뭘 눌러도 `AUTHORIZE_RUN_FAILED: RECOVERY_REQUIRED`만 뜬다 — 몇 초
기다린다고 풀리지 않는다. 지금은 이걸 OPC-UA로 풀어주는 가벼운 "Recover"
메서드가 없다(도메인 로직엔 `ApproveRecovery`가 있지만 role/physical_mode/
held-declaration 전제조건이 걸려 있어 아직 연결 안 함) — **provider,
runtime, aggregator 세 프로세스를 전부 죽이고 새 store 번호로 다시 띄우는
것만이 지금 유일한 복구 방법**이다:

```bash
# rx-platform 컨테이너 안
pkill -9 -f 'rx-omy-provider-host'
pkill -9 -f 'rx-cell-runtime start'
pkill -9 -f 'rx-opcua-aggregator'
sleep 1
# 그 다음 위 1)~4)를 새 N으로 다시 실행
```

### 실물 로봇 연결 시 (내일)

위와 완전히 동일한 명령어에서 **provider의 `--bridge` IP만 로봇의 실제 IP로
바꾸고 `--at-target-rad`는 빼면 된다** (안 붙이면 실측된 기본값 0.001 rad
그대로 감). omy_bridge가 로봇 쪽에서 이미 같은 프로토콜(`rx.provider.v1`,
TCP)로 떠 있다고 가정. RViz/Isaac Sim 단계는 실물에서는 필요 없음(있으면
그냥 관찰용).

### 알려진 제약 — 실물 연결 전 반드시 재확인

- `rx_provider_omy`가 `safety.mirror_state?`/`cell.physical_mode?`를 항상
  `OK`/`AUTO`로 답하도록 임시 처리되어 있다(`omy_provider.cpp`에 주석으로
  명시). 실제 안전 PLC 미러가 전혀 없는 상태에서 "안전함"을 주장하는
  것이므로, Isaac Sim 검증에는 문제없지만 **실물 로봇에 연결하기 전에 이
  부분을 반드시 다시 검토해야 한다** — 진짜 안전 인터록이 붙기 전까지는 이
  값이 항상 참을 반환한다는 뜻이다.
- **Isaac Sim이 가끔(대략 30번 중 1번꼴) Jog 트래젝토리를 아예 실행하지
  않는다** — `/joint_states` 속도가 0으로 유지되는 걸 직접 확인해서 RX
  코드가 아니라 Isaac Sim/`topic_based_ros2_control` 쪽 문제로 확인됨
  (2026-08-25/26 검증). `at_target_rad`를 넓혀도 고쳐지지 않는 유형(진짜로
  안 움직인 것)이라 임계값 튜닝으로는 못 없앤다 — 실물 로봇의 자체 모터
  컨트롤러에는 이 실패 모드가 없을 것으로 보이지만, 내일 실물 연결 시에도
  첫 며칠은 이 가능성을 염두에 두고 지켜볼 것.

## TODO

- History read.
