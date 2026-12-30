<div align="center">

<img src="assets/banner.svg" alt="Smart SDN: detects a broken link, moves traffic to another path and returns to the main path when the link is back" width="100%">

<br>
<br>

**A four-agent SDN controller running on GNS3 that detects link failures on its own, moves traffic to an alternative path with OpenFlow rules, and returns to the main path once the link recovers.**

<br>

![Python](https://img.shields.io/badge/Python-3.10-3776AB?style=for-the-badge&logo=python&logoColor=white)
![OpenFlow](https://img.shields.io/badge/OpenFlow-1.3-2563EB?style=for-the-badge)
![Controller](https://img.shields.io/badge/Controller-OS--Ken-0D9488?style=for-the-badge)
![Open vSwitch](https://img.shields.io/badge/Open%20vSwitch-4%20switches-0891B2?style=for-the-badge)
![GNS3](https://img.shields.io/badge/GNS3-2.2-7C3AED?style=for-the-badge)
![Streamlit](https://img.shields.io/badge/Streamlit-Dashboard-FF4B4B?style=for-the-badge&logo=streamlit&logoColor=white)
![CatBoost](https://img.shields.io/badge/CatBoost-SHADOW-FFCC00?style=for-the-badge)
[![License](https://img.shields.io/badge/License-MIT-22C55E?style=for-the-badge)](LICENSE)

**[📖 About](#-about)** · **[📊 Results](#-results)** · **[✨ Features](#-features)** · **[🧠 How It Works](#-how-it-works)** · **[🌐 Topology](#-network-topology)** · **[🤖 AI Agent](#-ai-agent)** · **[📺 Dashboard](#-dashboard)** · **[🚀 Getting Started](#-getting-started)** · **[🚧 Limitations](#-limitations)** · **[📚 Documentation](#-documentation)**

</div>

<br>

<table align="center">
<tr>
<td align="center" valign="top" width="20%"><h2>4 / 4</h2>failure cycles completed<br><sub>failover and failback, 27 December 2026</sub></td>
<td align="center" valign="top" width="20%"><h2>12.2 s</h2>failure detection<br><sub>mean of 3 runs, LLDP timeout</sub></td>
<td align="center" valign="top" width="20%"><h2>5.5 ms</h2>new path installed<br><sub>controller-internal time, not the outage</sub></td>
<td align="center" valign="top" width="20%"><h2>5 VLANs</h2>campus network<br><sub>connected to the live backbone</sub></td>
<td align="center" valign="top" width="20%"><h2>0.959</h2>CatBoost balanced accuracy<br><sub>offline; observer only</sub></td>
</tr>
</table>

> [!NOTE]
> This is a graduation project that runs in a virtual lab (GNS3). The network is managed by **four rule-based agents**. The AI agent is only an observer (**SHADOW** mode): it predicts the state of the network and never acts on it.

---

## 📖 About

### The problem

When a cable or port fails in a traditional network, each switch and router reacts on its own. Users stay offline until the protocols agree on a new path, or until someone finds the fault and fixes it by hand. It is also hard to see afterwards what happened, when, and why.

### The idea

Software-defined networking (SDN) separates the *decision* from the *forwarding*. Switches only forward packets according to rules; a central controller sees the whole network and decides what those rules are. **Smart SDN** uses this to build a network that repairs itself. When a backbone link breaks, the controller:

1. **notices** that the link is gone,
2. **confirms** that it is a failure,
3. **computes** another path on the current network map,
4. **installs** that path in the switches as OpenFlow rules,
5. **watches** the broken link, and
6. **returns** to the normal path once the link has been stable again.

No one has to intervene, and every step is recorded and shown live on a dashboard.

### What was built

| Part | What it is |
|:--|:--|
| **SDN backbone** | Four Open vSwitch switches connected in a ring, so there is always a second way around |
| **Controller** | An OS-Ken application in Python that discovers the network, forwards traffic and hosts the four agents |
| **Four agents** | Monitoring, Failure Detection, Routing and Recovery; each does one job and they cooperate through events |
| **Campus network** | A small enterprise network with five VLANs, a router, NAT, a firewall and WEB / DNS / DB servers |
| **AI Agent** | A CatBoost model that classifies the state of the network, as an observer only |
| **Dashboard** | A live web page showing the network, the agents, the failures and the AI predictions |
| **Experiment tools** | Scripts that collect data, label it with evidence, and turn raw records into tables and plots |

The backbone and the campus network were first built separately. On 27 December 2026 they were joined: the direct cable between the two campus distribution switches was removed, and that traffic now crosses the SDN backbone.

### Who makes the decisions?

The four agents are **rule-based**: the same situation always leads to the same decision, and the reason can be read in the log. The machine-learning model runs next to them and only reports what it thinks. This keeps the network predictable while showing how far a learned model can recognise the same events.

---

## 📊 Results

### Failover and failback (27 December 2026, live)

The OVS-1 ↔ OVS-2 link was suspended and resumed by hand in GNS3. In every cycle, traffic moved to OVS-1 → OVS-3 → OVS-4 → OVS-2 and then returned to the main path.

| Measurement | SDN test endpoints (mean, n=3) | Campus traffic (n=1) |
|:--|--:|--:|
| Failure detection (s, ±1) | 12.2 | 14.5 |
| `LINK_DOWN` → first `PATH_ACTIVE` (ms, controller-internal) | 5.5 | 50.6 |
| `LINK_UP` → `FAILBACK_COMPLETE` (s) | 12.3 | 14.2 |
| Lost pings (consecutive) | 12 / 150 | 14 / 150 |
| Host pairs moved | 1 | 28 |

<div align="center">
<img src="assets/campus_failover.png" width="760" alt="Campus failover experiment: during the failure, traffic drops on the main path and rises on the alternative path, 14 pings get no reply, and the AI Agent predicts FAILURE">

<sub>Campus experiment (WEB-SERVER → ADMIN-PC1). Top: traffic on the main path (blue) and the alternative path (orange). Middle: ping round-trip time, with unanswered pings shaded. Bottom: AI Agent predictions.</sub>
</div>

> [!IMPORTANT]
> **5.5 ms is not the outage time.** The user loses 11–14 pings, because almost all of the outage is spent on detection. How much Recovery reduces packet loss was not measured; there is no control experiment without Recovery.

### Stage 8 experiments (21–22 November 2026)

The first measured experiments gave mixed results: **6 of 12 passed and 6 failed.** One run with no failure at all still lost 64% of its packets, and the cause was not found.

| Scenario | Loss % (t1 / t2 / t3) | Passed |
|:--|:--|:--:|
| Normal network | 2 / 2 / **64** | 0 / 3 |
| Link failure | 3 / **70** / 5 | 2 / 3 |
| Automatic recovery | 1 / 1 / 0 | 1 / 3 |
| Failback | 0 / 7 / 0 | 3 / 3 |

Criteria and details: [Stage 8 report](deneyler/ASAMA_8_SONUC_RAPORU.md).

### Artificial intelligence

The dataset has 579 observations, 49 features and **37 independent experiment groups**. Models were evaluated with Leave-One-Group-Out: the tested group is never used in training.

| Model | Balanced accuracy | Macro F1 |
|:--|--:|--:|
| CatBoost | 0.959 | 0.965 |
| Random Forest | 0.955 | 0.962 |
| XGBoost | 0.950 | 0.953 |

- The 95% confidence interval for CatBoost is 0.907–0.997. **The differences between the models are not significant.**
- Live results and an explanation of the classes are in the [AI Agent](#-ai-agent) section.

All figures and their sources: [AKADEMIK_RAPOR_SONUCLARI.md](AKADEMIK_RAPOR_SONUCLARI.md).

---

## ✨ Features

<table>
  <tr>
    <td width="50%" valign="top">

### 🔁 Self-healing backbone
- Switches are discovered through OpenFlow and DPID, links through **LLDP**; no path is hard-coded
- The alternative path is computed on the current **NetworkX** graph
- Recovery rules apply only to known host pairs
- Failback starts after the link has been **stable for 10 s**
- LLDP protection against false link losses caused by controller pauses

</td>
    <td width="50%" valign="top">

### 🏫 Campus network
- **5 VLANs** for ADMIN, STAFF, GUEST, STUDENT and SERVER
- Inter-VLAN routing on ROUTER-1
- NAT and firewall with **nftables**; GUEST cannot reach the internal network except for DNS
- lighttpd, dnsmasq and MariaDB servers

</td>
  </tr>
  <tr>
    <td width="50%" valign="top">

### 🤖 Observer AI
- Classifies NORMAL / LOAD / CONGESTION / FAILURE
- Runs in a **separate process** from the controller, with no return channel
- Reports `UNKNOWN` instead of guessing when confidence is below 0.9

</td>
    <td width="50%" valign="top">

### 📺 Live dashboard
- **Detailed Panel:** ports, traffic, events, failure history and AI predictions
- **Presentation Mode:** network map, agent chain and timeline
- Read-only; it never interferes with the controller

</td>
  </tr>
</table>

---

## 🧠 How It Works

### 1. Discovering the network

Nothing about the topology is written into the code. Switches announce themselves when they connect over OpenFlow, each with its own ID (DPID). The controller then sends LLDP packets out of the switch ports; when one arrives at another switch, the link between them is known. The result is kept as a **NetworkX** graph with 4 nodes and 4 links.

### 2. Normal forwarding

While the network is healthy, the controller works as a learning switch: it remembers which MAC address sits behind which port and installs a matching rule. Because the backbone is a ring, broadcast packets could circulate forever. To prevent this, the controller computes a **spanning tree** and floods broadcasts only along it.

### 3. Detecting a failure

Suspending a link in GNS3 does not bring the switch port down; the port still looks healthy. Port status alone is therefore not enough. The controller relies on LLDP instead: if a link carries no LLDP packet for **10 seconds**, it is removed from the graph. This check runs every 5 seconds, which is why detection takes 11–14.5 s in the measurements.

### 4. From failure to recovery

```mermaid
sequenceDiagram
    participant M as Monitoring
    participant F as Failure Detection
    participant R as Routing
    participant H as Recovery
    participant O as Open vSwitch
    M->>F: LINK_DOWN
    F->>R: LINK_FAILURE
    R->>H: RECOVERY_REQUEST + alternative path
    H->>O: OpenFlow rules
    Note over H,O: PATH_ACTIVE
    M->>H: LINK_UP
    Note over H: wait for 10 s of stability
    H->>O: delete recovery rules
    Note over H,O: FAILBACK_COMPLETE
```

### 5. A real failure, step by step

These are the recorded events of the campus experiment on 27 December 2026. `WEB-SERVER` was pinging `ADMIN-PC1` while the OVS-1 ↔ OVS-2 link was cut.

| Time after the cut | Event | What happened |
|--:|:--|:--|
| 0 s | *Suspend* | The link is cut by hand in GNS3; pings start to get lost |
| 14.5 s | `LINK_DOWN` | LLDP has timed out; the link is removed from the graph |
| + < 1 ms | `LINK_FAILURE` | Failure Detection confirms the failure |
| + < 1 ms | `ALTERNATIVE_PATH` | Routing finds OVS-1 → OVS-3 → OVS-4 → OVS-2 (3 hops) |
| + 2 ms | `FLOW_INSTALL_START` | Recovery starts installing 224 rules for 28 host pairs |
| + 51 ms | `PATH_ACTIVE` | The first pair is on the new path; pings are answered again |
| 50 s | *Resume* | The link is restored by hand |
| 50.4 s | `LINK_UP` → `FAILBACK_PENDING` | The link is seen again; the 10 s stability wait starts |
| 64.6 s | `FAILBACK_COMPLETE` | The 224 recovery rules are deleted and traffic is back on the main path |

The *Suspend* and *Resume* times are accurate to about ±1 s; the rows marked "+" are measured from `LINK_DOWN`.

### Agents

Agents never call each other directly; they publish and subscribe to events through the [`EventBus`](utils/event_bus.py). Each agent can therefore be tested on its own, and an error in one does not stop the others.

| Agent | Listens to | Decides | Publishes |
|:--|:--|:--|:--|
| [**Monitoring**](agents/monitoring_agent.py) | Topology changes, port statistics every 5 s | Turns raw counters into speed, packet rate, drops and errors | `LINK_DOWN`, `LINK_UP`, `PORT_METRICS` |
| [**Failure Detection**](agents/failure_agent.py) | `LINK_DOWN`, `LINK_UP`, `PORT_METRICS` | Whether a port is `HEALTHY`, `DEGRADED` or `FAILED` | `LINK_FAILURE`, `PORT_HEALTH_CHANGED` |
| [**Routing**](agents/routing_agent.py) | `LINK_FAILURE`, `PORT_HEALTH_CHANGED` | The path with the fewest hops that avoids the failed link | `RECOVERY_REQUEST` |
| [**Recovery**](agents/recovery_agent.py) | `RECOVERY_REQUEST`, `LINK_UP` | Which host pairs are affected and which rules they need | OpenFlow rules, `PATH_ACTIVE`, `FAILBACK_COMPLETE` |

A port counts as `DEGRADED` when it drops at least 5% of its packets, or has at least 1% errors, in two samples in a row. If a degraded port belongs to a backbone link, Routing also looks for a path around it. The thresholds are fixed values chosen for the lab.

### Recovery rules

Recovery is deliberately cautious: it changes only what the failure affects, and it can always undo its own work.

- Rules match on `in_port + eth_src + eth_dst`; no unrestricted forwarding rule is installed.
- Each host pair gets rules in both directions on every switch of the new path (8 rules for the 4-switch path).
- Rules are marked with `cookie=0x6E` and `priority=100`, so they take precedence over normal rules and can be deleted separately.
- If a rule cannot be sent, the rules installed so far are rolled back.
- If the recovery path also fails, the session is closed (`SESSION_INVALIDATED`).
- If there is no alternative path, `NO_ALTERNATIVE_PATH` is logged; if no traffic is affected, `SKIPPED` is logged. The system never reports a false success.

### Problems solved along the way

| Problem | Solution |
|:--|:--|
| Broadcasts circulated in the ring, and MAC addresses appeared to jump between ports | Flooding only along a computed spanning tree |
| When the virtual machine paused for about 14 s, LLDP timed out and all four healthy links were reported as broken | A [stall guard](utils/link_stall_guard.py) notices the pause and waits up to 4 s for LLDP to confirm each link before reporting a failure |
| A resumed link could briefly form a loop before LLDP saw it again | A port once known as a backbone link stays closed to broadcasts until LLDP confirms it |
| The model and the controller needed different Python environments | The AI Agent became a separate process with a one-way connection |

---

## 🧩 Architecture

```mermaid
flowchart TB
    subgraph CAMPUS["🏫 Campus network"]
        USERS["ADMIN · STAFF · STUDENT · GUEST"]
        ACCESS["Access and distribution switches"]
        ROUTER["ROUTER-1 · VLAN routing · NAT · firewall"]
        SERVICES["WEB · DNS · DB"]
        USERS --> ACCESS
        SERVICES --> ACCESS
        ROUTER --> ACCESS
    end

    OVS["🌐 SDN backbone · 4 x Open vSwitch"]

    subgraph CONTROL["⚙️ Controller · OS-Ken"]
        TOPO["LLDP + NetworkX topology"]
        BUS["EventBus"]
        AGENTS["Monitoring · Failure · Routing · Recovery"]
        TOPO --> BUS
        BUS <--> AGENTS
    end

    ACCESS <-->|"802.1Q trunk"| OVS
    OVS <-->|"OpenFlow 1.3"| CONTROL
    CONTROL -->|"runtime/state.json"| UI["📺 Streamlit dashboard"]
    CONTROL -->|"one-way UNIX socket"| AI["🤖 CatBoost AI Agent · SHADOW"]
    AI -->|"prediction log"| UI
```

---

## 🌐 Network Topology

```mermaid
flowchart LR
    A["ADMIN · STUDENT · SERVER"] --- D1["DIST-SW1"]
    D1 --- S1(("OVS-1"))
    S1 ---|"main path"| S2(("OVS-2"))
    S1 --- S3(("OVS-3")) --- S4(("OVS-4")) --- S2
    S2 --- D2["DIST-SW2"]
    D2 --- B["STAFF · GUEST · ROUTER-1"]
```

GNS3 project: [`gns3/Smart_SDN_MultiAgent_v2_Work.gns3`](gns3/Smart_SDN_MultiAgent_v2_Work.gns3) (31 nodes, 33 links).

<div align="center">
<img src="assets/screenshots/gns3_topology.jpg" width="820" alt="GNS3 workspace: four Open vSwitch nodes in the middle, connected to the two distribution switches, the access switches and user PCs on both sides, the servers and router at the top, and the management switch">

<sub>The running topology in GNS3. The backbone switches are in the middle; the ADMIN and STUDENT devices are on the left, STAFF and GUEST on the right, and the servers at the top. MGMT-SW connects the switches to the controller.</sub>
</div>

| VLAN | Group | Subnet | Gateway |
|:--:|:--|:--|:--|
| 10 | ADMIN | `10.10.10.0/24` | `10.10.10.1` |
| 20 | STAFF | `10.10.20.0/24` | `10.10.20.1` |
| 30 | GUEST | `10.10.30.0/24` | `10.10.30.1` |
| 40 | STUDENT | `10.10.40.0/24` | `10.10.40.1` |
| 50 | SERVER | `10.10.50.0/24` | `10.10.50.1` |

| Server | IP | Software |
|:--|:--|:--|
| WEB-SERVER | `10.10.50.10` | [lighttpd](configs/web/) |
| DNS-SERVER | `10.10.50.53` | [dnsmasq](configs/dns/) |
| DB-SERVER | `10.10.50.20` | [MariaDB](configs/db/) |

### Who can reach what

Devices in the same VLAN talk through the switches; traffic between VLANs goes through `ROUTER-1`, where an [nftables firewall](configs/router/filter.nft) applies these rules:

| From | Other user VLANs | Servers | Internet |
|:--|:--:|:--:|:--:|
| ADMIN | ✅ | ✅ | ✅ |
| STAFF | ❌ | ✅ | ✅ |
| STUDENT | ❌ | ✅ | ✅ |
| GUEST | ❌ | DNS only | ✅ |

Replies to connections that are already open are always allowed. The GUEST rules were seen working on the live network; the STAFF and STUDENT blocks were tested offline only.

### What crosses the backbone

ADMIN, STUDENT and the servers sit behind `DIST-SW1`; STAFF, GUEST and the router sit behind `DIST-SW2`. A student opening the web page, for example, reaches the router over the backbone and comes back over it to the server, so a backbone failure is felt by real campus traffic.

### Test endpoints

`PC1`, `PC2` (`10.0.0.1`, `10.0.0.2`) and `AlpineLinux-1`, `AlpineLinux-2` (`10.0.0.101`, `10.0.0.102`) are test endpoints used only for the failover measurements.

<details>
<summary><b>Checking the MariaDB connection</b></summary>

<br>

MariaDB provides a real database service on the campus network; it plays no part in routing or recovery. From the DB-SERVER console:

```bash
mariadb -h 10.10.50.20 -P 3306 -u webapp -p
```

```sql
USE smart_sdn;
SELECT * FROM network_status LIMIT 5;
```

The password is not stored in the repository.

</details>

<details>
<summary><b>Why Open vSwitch?</b></summary>

<br>

The backbone uses Open vSwitch because it supports OpenFlow: the controller can load the computed alternative path into the switches as rules. The simple Ethernet switch in GNS3 cannot be managed with OpenFlow. OVS is open source and runs as a Docker container in GNS3. A similar system could be built with other switches that support OpenFlow.

</details>

---

## 🤖 AI Agent

The rules of the four agents answer one question: *is the link up or down?* The AI Agent looks at a wider one: *what state is the whole network in?* Every 5 seconds it receives the port counters of all switches and chooses one of four classes.

| Class | Meaning | How the examples were produced | Observations | Experiments |
|:--|:--|:--|--:|--:|
| `NORMAL` | No fault, no added load | Network left alone, with light ping traffic | 280 | 5 |
| `LOAD` | Busy but healthy | Rate-limited TCP traffic between two hosts | 95 | 12 |
| `CONGESTION` | More traffic than a link can carry | Backbone link limited with `tc`, then filled with traffic | 117 | 12 |
| `FAILURE` | A backbone link is broken | Link suspended in GNS3 | 87 | 14 |

There are 42 experiments; one of them covers two classes. Experiments that were run as pairs count as one group, which leaves 37 independent groups.

### What the model sees

49 features are computed from the port counters: traffic volume and packet rate, average packet size, differences between the two ends of a link, the distribution of traffic over switches and links, and the change over the last seconds. The two-ended comparison is there for failures: when one end sends packets that the other end never receives, the link may be broken even though both ports still report themselves as up.

### How it was evaluated

Neighbouring 5-second windows from one experiment are very similar, so a random split would give flattering results. All windows of a group were therefore kept together, and each group was tested by a model that had never seen it.

### Why it is safe

- It runs in its own process and receives data over a **one-way** socket; there is no channel back to the controller.
- It has no "active" mode. If the model crashes or is missing, the network keeps running unchanged.
- Below 90% confidence, or without enough history, it answers `UNKNOWN`.
- If the model says `FAILURE` but Failure Detection has not confirmed one, the result is recorded as *suspected*, not as a fact.

### On the live network

| Session | Windows | Correct | Wrong | `UNKNOWN` |
|:--|--:|--:|--:|--:|
| 7 December, all four classes | 47 | 35 | 0 | 12 |
| 27 December, four failures (outage windows only) | 53 | 40 | 0 | 13 |
| 27 December, campus failure (outage windows only) | 10 | 9 | 0 | 1 |

These are small samples. Outside the outages the model is less certain on campus traffic; see [Limitations](#-limitations).

<div align="center">
<img src="assets/screenshots/ai_panel.jpg" width="820" alt="AI panel of the dashboard: the latest prediction is NORMAL with 95.9 percent confidence, above a timeline of 295 windows with a block of FAILURE predictions during the outage">

<sub>The AI panel after the campus session of 27 December: 295 windows, of which 229 <code>NORMAL</code>, 9 <code>FAILURE</code>, 2 <code>CONGESTION</code> and 55 <code>UNKNOWN</code>. The red block is the outage; the line shows the model's confidence.</sub>
</div>

---

## 📺 Dashboard

The controller writes its state to `runtime/state.json`, and a Streamlit page reads that file. The page cannot change anything in the network, so it can be opened or closed at any time. Its interface is in Turkish.

<div align="center">
<img src="assets/screenshots/dashboard.jpg" width="820" alt="Detailed Panel: controller online, 4 switches, 4 active links, 0 active failures, recovery idle, the live topology on the left and the four agent cards on the right">

<sub>The Detailed Panel about ten minutes after the campus failure of 27 December. All four links are active again; the agent cards still show the last events: the 3-hop alternative path and <code>FAILBACK_COMPLETE</code>.</sub>
</div>

| View | Shows |
|:--|:--|
| **Presentation Mode** | Status cards for the controller, switches, links and recovery; a live network map with healthy links, broken links and the active recovery path in different colours; the chain of agents; and a timeline from detection to failback |
| **Detailed Panel** | State of every port, traffic, packet rate, drops and errors; traffic charts; switch inventory; agent statistics; failure history; a filterable event log; and the AI predictions |

---

## 🧰 Tech Stack

| Layer | Technology |
|:--|:--|
| Simulation | GNS3, Docker, VPCS, Alpine Linux, VirtualBox (Ubuntu 22.04) |
| SDN | Open vSwitch, OpenFlow 1.3, OS-Ken, LLDP |
| Topology and routing | NetworkX |
| Artificial intelligence | CatBoost, XGBoost, scikit-learn |
| Dashboard | Streamlit, Plotly, pandas |
| Campus services | nftables, lighttpd, dnsmasq, MariaDB |
| Automation and testing | Bash, Docker CLI, pytest |

---

## 📁 Project Structure

```text
smart-sdn-gns3/
├── controller/          # OS-Ken controller, OpenFlow events
├── agents/              # Monitoring, Failure, Routing, Recovery and AI Agent
├── topology/            # NetworkX topology
├── utils/               # EventBus, state output, AI bridge, LLDP protection, data collection
├── ai_service/          # separate process of the AI Agent
├── ml/                  # models, training, evaluation and plots
├── dashboard/           # Detailed Panel and Presentation Mode
├── configs/             # router, dns, web and db configurations
├── gns3/                # GNS3 project
├── datasets/            # labelled datasets and quality reports
├── deneyler/            # experiments: tools, results, evidence and reports
├── tests/               # offline system tests
├── docs/                # development history
├── assets/              # README images and screenshots
└── start_*.sh           # launchers for the controller, dashboard and AI Agent
```

---

## 🚀 Getting Started

### Prerequisites

- Linux based on Ubuntu 22.04 (the project used a VirtualBox virtual machine)
- GNS3 2.2, Docker and an Open vSwitch image
- Python 3.10; for the controller: `python3-os-ken` 2.3.1, `python3-eventlet` 0.30.2, `python3-networkx` 2.4

The GNS3 images are not in the repository; the same environment has to be prepared on another computer.

### 1. Clone the repository

```bash
git clone https://github.com/betulaltunyuva/smart-sdn-gns3.git
cd smart-sdn-gns3
```

### 2. Start the backbone and the controller

Open the GNS3 project, start the four OVS nodes first, then run:

```bash
SDN_AI_AGENT=shadow ./start_sdn.sh
```

The script finds the OVS containers, configures OpenFlow 1.3 and starts the controller. If you do not need the AI Agent, `./start_sdn.sh` is enough.

> [!IMPORTANT]
> Start the campus devices **after** the controller log shows four links (`edge_count=4`). Log: `tail -f logs/controller.log`

### 3. Start the AI Agent (optional)

```bash
python3 -m venv ml/.venv
ml/.venv/bin/pip install -r ml/requirements.txt
./start_ai_agent.sh
```

It uses the CatBoost model in the repository. Start it **before** the dashboard.

### 4. Open the dashboard

```bash
python3 -m venv .venv
.venv/bin/pip install -r dashboard/requirements.txt
./start_dashboard.sh
```

- Detailed Panel: `http://127.0.0.1:8501/`
- Presentation Mode: `http://127.0.0.1:8501/?mode=sunum`

### 5. Try a failure

Run `ping 10.0.0.2` in the `PC1` console. In GNS3, **Suspend** the OVS-1 ↔ OVS-2 link, **Resume** it after a while, and watch the dashboard.

<details>
<summary><b>If OVS does not connect after restoring a saved virtual machine</b></summary>

<br>

The OVS management IP addresses may have been lost. Check the `virbr0` network, the IPv4 address of the OVS management interface and the `is_connected` value in the `ovs-vsctl` output, then run `./start_sdn.sh` again. Do not start a second controller.

</details>

---

## 🧪 Tests

The tests run offline and do not need GNS3.

```bash
python3 -m pytest -q tests deneyler/tests
ml/.venv/bin/python -m pytest -q ml/tests
```

| Test group | Development machine (27 December 2026) | Clean clone |
|:--|:--|:--|
| System (`tests`, `deneyler/tests`) | 327 passed | 327 passed |
| AI (`ml/tests`) | 89 passed | 64 passed, 25 skipped |

They cover the controller, the agents, failover and failback on simulated topologies, VLAN isolation, data collection and the AI Agent. The skipped tests need the RF model and raw records, which are not kept in the repository ([details](FINAL_PROJECT_AUDIT.md)).

---

## 🚧 Limitations

- **Lab environment:** one topology, a virtual network, light traffic and failures applied by hand. The results are no guarantee for a real network.
- **Campus failover is a single experiment.** The two cables connecting the campus to the backbone have no backup, and STAFF and GUEST internet traffic does not cross the backbone.
- **Detection is slow** (11–14.5 s) because it depends on the LLDP timeout.
- **LLDP instability:** in some sessions all four links dropped at once. Protection was added for the cases caused by controller pauses; the cause of the events where LLDP stopped completely is unknown.
- **The model is unsure about campus traffic:** it was not trained on it. In the campus experiment all 7 windows before the failure were `UNKNOWN`, and 2 windows earlier in the session were wrongly called `CONGESTION`.
- **The dataset is small:** the NORMAL class comes from only 5 groups, and failure under load is a single experiment.
- **LOAD–CONGESTION separation relies on packet size:** without packet size, balanced accuracy drops from 0.957 to 0.872.

Full list: [AKADEMIK_RAPOR_SONUCLARI.md](AKADEMIK_RAPOR_SONUCLARI.md) and [development history, section 20](docs/GELISTIRME_GECMISI.md#20-bilinen-sorunlar-ve-sınırlamalar).

---

## 📚 Documentation

The detailed documents are in Turkish.

| Document | Content |
|:--|:--|
| [Graduation project report (PDF)](docs/Smart_SDN_GNS3_Bitirme_Raporu.pdf) | Full report: design, method, experiments, results and limitations |
| [AKADEMIK_RAPOR_SONUCLARI.md](AKADEMIK_RAPOR_SONUCLARI.md) | All verified results and limitations |
| [Failover experiments](deneyler/son_canli_dogrulama_20261227/README.md) | Live session of 27 December: tables, plots and raw evidence |
| [Campus integration](deneyler/kampus_entegrasyon/README.md) | Connecting the campus to the backbone, and the live experiment |
| [Model comparison](ml/ASAMA10_GELISMIS_MODEL_KARSILASTIRMASI.md) | CatBoost, XGBoost and Random Forest |
| [Live AI test](ml/ASAMA10_CATBOOST_CANLI_TEST_SONUCLARI.md) | CatBoost SHADOW results |
| [Datasets](datasets/README.md) | Fields, labelling and versions |
| [Development history](docs/GELISTIRME_GECMISI.md) | Detailed records of each stage |
| [Weekly progress](HAFTALIK_GELISME.md) | Weekly work log |
| [Project audit](FINAL_PROJECT_AUDIT.md) | Checks before submission |

---

## 🎯 Roadmap

- [x] Campus network: VLANs, routing, NAT, firewall and servers
- [x] OpenFlow 1.3 backbone and topology discovery with LLDP
- [x] Failure detection, recovery and failback with four agents
- [x] Live dashboard and Presentation Mode
- [x] Measured experiments, labelled dataset and model comparison
- [x] Live test of the CatBoost AI Agent in SHADOW mode
- [x] Campus network connected to the SDN backbone
- [ ] Comparison with Recovery on and off
- [ ] Failure experiments under load and model training on campus traffic
- [ ] Redundant campus links and faster detection (e.g. BFD)
- [ ] Advanced security and policy scenarios

---

## 📄 License

This project is released under the [MIT License](LICENSE).

---

## 👩‍💻 Developer

<div align="center">

**Betül Altunyuva**

Software Engineering Student

<a href="https://betulaltunyuva.github.io/"><img src="https://img.shields.io/badge/Portfolio-0891B2?style=for-the-badge&logo=googlechrome&logoColor=white" alt="Portfolio"></a>
<a href="https://www.linkedin.com/in/bet%C3%BCl-altunyuva-1a2230295"><img src="https://img.shields.io/badge/LinkedIn-0A66C2?style=for-the-badge&logo=linkedin&logoColor=white" alt="LinkedIn"></a>
<a href="https://github.com/betulaltunyuva"><img src="https://img.shields.io/badge/GitHub-181717?style=for-the-badge&logo=github&logoColor=white" alt="GitHub"></a>

<br>
<br>

### 🔁 Detect. Reroute. Return.

</div>
