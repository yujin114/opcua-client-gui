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

### 빠른 시작 — `restart_stack.sh`

`rx-platform` 컨테이너 안의 `/tmp/restart_stack.sh`가 아래 "수동 기동
순서"를 전부 대신 해준다. **평소엔 이 스크립트 하나만 알면 된다.**

```bash
docker exec -it rx-platform bash
/tmp/restart_stack.sh          # 숫자 없이 — 다음 store 번호를 알아서 골라 씀
```

이게 하는 일: provider → runtime → aggregator를 기존 프로세스 정리 후
순서대로(각 단계 사이에 붙을 시간을 주고) 새 store로 재기동하고,
`--at-target-rad 0.02`(아래 "알려진 제약" 참고)까지 붙여서 띄운다. 끝나면
`=== provider ===`/`=== runtime ===`/`=== aggregator ===` 로그를 보여준다 —
provider/runtime 쪽에 에러 없이 `ready`/`command_api=available`이 보이면
정상이다.

**이 스크립트는 컨테이너 `/tmp`에만 있어서 컨테이너를 새로 만들면
사라진다.** 없어졌으면 아래 전체 내용을 그대로 파일로 만들어서
(`docker cp` 또는 컨테이너 안에서 직접 `cat > /tmp/restart_stack.sh <<'EOF' ... EOF`)
`chmod +x`만 다시 해주면 된다:

```bash
#!/bin/bash
set -e
PROFILE_DIGEST=966b8717219658580f62af3f4771c99750dc5f34cca6b2b3d044a5d55dc05d0e
cd /opt/rx/src
# N은 생략 가능 -- 생략하면 디스크에 있는 teach*.db 중 제일 큰 번호+1을 씀.
N="$1"
if [ -z "$N" ]; then
  LAST=$(ls /tmp/teach*.db 2>/dev/null | sed -E 's#.*/teach([0-9]+)\.db#\1#' | sort -n | tail -1)
  N=$(( ${LAST:-0} + 1 ))
fi
echo "using store number ${N}"
pkill -9 -f "rx-omy-provider-host" 2>/dev/null || true
pkill -9 -f "rx-cell-runtime start" 2>/dev/null || true
pkill -9 -f "rx-opcua-aggregator" 2>/dev/null || true
sleep 1
rm -f /tmp/teach${N}.db /tmp/teach-provider3.sock /tmp/omy-telemetry.sock
/opt/rx/stage/bin/rx-cell-runtime provision --store /tmp/teach${N}.db --cell cell-1 --stream stream-1 --profile-digest ${PROFILE_DIGEST} --schema-digest schema-v1
nohup /opt/rx/stage/bin/rx-omy-provider-host --socket /tmp/teach-provider3.sock --store /tmp/omy-provider${N}.db --bridge 172.18.0.1:7601 --dispatch --telemetry-socket /tmp/omy-telemetry.sock --at-target-rad 0.02 > /tmp/provider${N}.log 2>&1 &
sleep 1
nohup /opt/rx/stage/bin/rx-cell-runtime start --store /tmp/teach${N}.db --socket /tmp/teach-command3.sock --cell cell-1 --stream stream-1 --catalog contracts/catalog --profile tests/profiles/teach_min.machine_profile.yaml --provider-socket /tmp/teach-provider3.sock > /tmp/runtime${N}.log 2>&1 &
sleep 1.5
nohup /opt/rx/stage/bin/rx-opcua-aggregator /tmp/teach${N}.db /tmp/teach${N}-adapter.txt /tmp/teach${N}-invocation.txt cell-1 /tmp/teach-command3.sock /tmp/omy-telemetry.sock > /tmp/aggregator${N}.log 2>&1 &
sleep 1.5
echo "=== provider ==="; cat /tmp/provider${N}.log
echo "=== runtime ==="; cat /tmp/runtime${N}.log
echo "=== aggregator (tail) ==="; tail -3 /tmp/aggregator${N}.log
```

이 스크립트는 **rx-platform 컨테이너 쪽(provider/runtime/aggregator)만**
재기동한다. Isaac Sim/pendant_sim/omy_bridge/RViz(아래 "Isaac Sim 쪽" 4개
프로세스)는 별개이고, 한번 떠 있으면 rx-platform을 몇 번을 재기동해도 안
건드려도 된다 — 심지어 대부분의 fault도 이쪽을 재기동할 필요가 없다.

### 수동 기동 순서 (참고용 — 위 스크립트가 하는 일을 그대로 풀어쓴 것)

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
  --at-target-rad 0.02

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

### Isaac Sim 쪽 4개 프로세스 — 한 번만 띄우고, 절대 중복 실행하지 말 것

```bash
# aw_ws 컨테이너: Isaac Sim
./third_party/IsaacLab/isaaclab.sh -p scripts/omy_cell_demo.py \
  --grasp friction --control rx --rx-localhost --headless

# cyclo_jazzy 컨테이너: pendant_sim(가짜 ros2_control)
export PENDANT_RMW_IMPLEMENTATION=rmw_cyclonedds_cpp
ros2 launch pendant_sim isaac.launch.py

# cyclo_jazzy 컨테이너: omy_bridge
ros2 run omy_bridge omy_bridge 0.0.0.0 7601

# 필요하면 RViz로 눈으로 확인 (rx_poc/install/setup.bash 소싱 필수 —
# 안 하면 메시 로드 실패로 "Errors loading geometry"가 뜬다)
source install/setup.bash && ros2 run rviz2 rviz2 \
  -d install/open_manipulator_description/share/open_manipulator_description/rviz/open_manipulator.rviz
```

**절대 이 4개 명령을 이미 떠 있는데 또 실행하지 않는다.** `pendant_sim`이나
`omy_bridge`를 중복 실행하면 `ros2_control_node` 두 개가 같은 Isaac Sim
DDS 토픽(`/isaac_joint_states`, `/isaac_joint_commands`)을 놓고 서로
충돌해서 — 트래젝토리가 랜덤하게 무시되는 것처럼 보인다(2026-08-26 새벽에
정확히 이 증상으로 몇 시간을 날렸다). 확인법:

```bash
docker exec cyclo_jazzy bash -lc \
  "ps aux | grep -E 'omy_bridge|ros2_control_node|isaac.launch|rviz2' | grep -v grep | grep -v defunct"
```

`ros2_control_node`/`omy_bridge`/`isaac.launch.py`가 각각 **한 줄씩만**
나와야 정상이다. 두 줄 이상 보이면(특히 `ros2_control_node`) 나중에 뜬
쪽의 PID를 `kill -9`로 정리한다 — 어느 쪽이 나중에 떴는지는 `ps aux`
출력의 START 시각 컬럼으로 판단한다.

모션 도어는 pendant_sim/omy_bridge를 (재)기동할 때마다 기본 INHIBITED로
닫혀 있어서 Jog를 눌러도 아무 반응이 없다 — `rx-platform` 재시작과는
무관하게, **omy_bridge 자체를 새로 띄웠을 때만** 다시 열어주면 된다:

```bash
/opt/rx/stage/bin/rx-omy-cell --host 172.18.0.1 --port 7601 --servo on --dispatch
```

이 명령은 자체적으로 8초짜리 프로브 이동을 하나 실행하는데, 그 프로브 자체가
아래 "알려진 제약"의 Isaac Sim 미실행 문제에 걸려서 가끔
`terminate called ... provider lifecycle exceeded its bounded poll budget`로
죽는다 — 그래도 `device.permit_motion!` 자체(도어를 여는 것)는 프로브
이동 전에 이미 서버에 반영되니, 크래시가 나도 도어는 열려 있다. 안심하고
Jog를 눌러보면 된다. 정 불안하면 `omy_bridge` 로그에서 `motion PERMITTED`
줄이 찍혔는지 확인:

```bash
docker exec cyclo_jazzy bash -lc "tail -5 /tmp/omy_bridge_clean.log"
```

### job이 fault 났을 때 (RECOVERY_REQUIRED)

Jog/Program 실행 중 job 하나가 실패하면(아래 "알려진 제약"의 Isaac Sim
트래젝토리 미실행처럼) 해당 Cell의 run이 `RECOVERY_REQUIRED`로 잠기고, 그
뒤로는 뭘 눌러도 `AUTHORIZE_RUN_FAILED: RECOVERY_REQUIRED`만 뜬다 — 몇 초
기다린다고 풀리지 않는다. 지금은 이걸 OPC-UA로 풀어주는 가벼운 "Recover"
메서드가 없다(도메인 로직엔 `ApproveRecovery`가 있지만 role/physical_mode/
held-declaration 전제조건이 걸려 있어 아직 연결 안 함 — 제대로 만들려면
그 전제조건들을 검증하며 새로 짜야 해서, 급하게 붙이는 대신 지금은 보류함).
**"빠른 시작"의 `restart_stack.sh`를 인자 없이 실행하는 것이 지금 유일한
복구 방법**이다 — Isaac Sim/pendant_sim/omy_bridge는 그대로 두고
rx-platform 세 프로세스만 새 store로 재기동되므로, GUI에서 재연결만 하면
바로 다시 쓸 수 있다.

### 실물 로봇 연결 시 (내일)

위와 완전히 동일한 명령어에서 **provider의 `--bridge` IP만 로봇의 실제 IP로
바꾸고 `--at-target-rad`는 빼면 된다** (안 붙이면 실측된 기본값 0.001 rad
그대로 감). omy_bridge가 로봇 쪽에서 이미 같은 프로토콜(`rx.provider.v1`,
TCP)로 떠 있다고 가정. RViz/Isaac Sim 단계는 실물에서는 필요 없음(있으면
그냥 관찰용).

### 알려진 제약 — 실물 연결 전 반드시 재확인

- `rx_provider_omy`가 `safety.mirror_state?`/`cell.physical_mode?`를 항상
  `OK`/`AUTO`로 답하도록 임시 처리되어 있다(`omy_provider.cpp`에 주석으로
  명시, 2026-08-26에 코드 리뷰로 재확인). `teach_min`/`jog_min`/
  `cta_experiment` 세 프로파일 전부 이 두 캐패빌리티를
  `{availability: present, evidence: bench}`로 거짓 주장까지 하고 있어서,
  `rx-admit`은 이 gap을 아예 못 본다 — CTA 실험 경로도 같은 거짓말을 깔고
  있어서 우회로가 못 된다. **2026-08-26 실물(192.168.50.165) 첫 연결 전
  확인한 것: 이 셀의 유일한 안전장치는 estop이고, 이건 모터 전원/토크를
  전기적으로 끊는 하드웨어 차단기라 이 소프트웨어 조작과 무관하게
  작동한다** — 그래서 그날 연결을 진행했다. **이 판단은 이 셀에 그
  estop뿐일 때만 유효하다** — 도어 인터록/라이트커튼 등 PLC로 들어가는
  안전장치가 하나라도 추가되거나, 이 provider를 다른 셀에 재사용하는
  순간, 그 장치의 실제 상태도 이 조작된 값에 가려서 무시된다. `known-
  issues/` 메커니즘은 서드파티 컴포넌트 전용으로 하드코딩돼 있어서
  (`tools/contracts/verify_component_descriptors.py`) 이 gap을 그
  기계판독 목록에 바로 넣을 수 없었다 — 제대로 고치려면 (a) 실제
  safety-PLC/키스위치를 붙여 정직하게 읽거나, (b) 프로파일의 거짓 주장을
  제거하고 admission이 볼 수 있는 형태의 명시적 예외(waiver) 경로를
  만들어야 한다(프로파일만 정직하게 고치면 지금 구조상 Jog 전체가
  REJECTED로 막힌다 — 확인함). **두 번째 안전장치를 추가하기 전에 반드시
  해결할 것.**
- **Isaac Sim이 가끔(대략 10~15번에 1번꼴) Jog 트래젝토리를 아예 실행하지
  않는다** — `/joint_states` 속도가 0으로 유지되는 걸 직접 확인해서 RX
  코드가 아니라 Isaac Sim/`topic_based_ros2_control` 쪽 문제로 확인됨
  (2026-08-25/26 검증). `at_target_rad`를 넓혀도 완전히 없어지지 않는
  유형(관측된 실패 오차가 0.016~0.036 rad로 넓게 퍼져 있어, 임계값을
  올리면 일부는 잡히지만 진짜로 안 움직인 큰 오차는 여전히 걸린다) — 실물
  로봇의 자체 모터 컨트롤러에는 이 실패 모드가 없을 것으로 보이지만, 내일
  실물 연결 시에도 첫 며칠은 이 가능성을 염두에 두고 지켜볼 것. Fault가
  나면 위 "job이 fault 났을 때" 절대로 `restart_stack.sh`(인자 없이)로
  복구한다.
- **pendant_sim/omy_bridge를 중복 실행하면 위 실패율이 훨씬 심해진다**
  (2026-08-26 새벽 확인 — 중복된 `ros2_control_node` 두 개가 같은 DDS
  토픽을 놓고 충돌하면서 거의 모든 클릭이 실패하는 것처럼 보였다. 정리하고
  나니 원래의 10~15번에 1번꼴로 돌아왔다). 이 두 실패 모드를 구분하려면
  위 "Isaac Sim 쪽 4개 프로세스" 절의 `ps aux` 확인 명령으로 중복부터
  배제할 것.

## TODO

- History read.
