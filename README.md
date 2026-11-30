NetPulse

A local network diagnostics and monitoring tool for Windows, built with Python and Flask. It combines a dashboard with simulated outage scenarios, live diagnostic tools, and continuous host monitoring with alerts.

NetPulse dashboard

Features
Overview dashboard: connectivity status, average, minimum and maximum latency, packet loss, DNS status, and 48-hour latency and loss charts.
Simulated scenarios: normal connectivity, high latency, packet loss, DNS failure and unreachable destination. Simulated data is always labelled.
Live diagnostics: ping, traceroute (tracert on Windows) and a DNS check that compares your system resolver with Google, Cloudflare and Quad9. Live results are labelled separately.
Host monitoring: register devices with a polling interval, latency and loss thresholds, and see availability, average latency, loss, last check time and alerts. Polling can be paused.
CSV export of dashboard data.
Requirements
Windows 10/11 (Linux and macOS also work for the tools)
Python 3.9 or newer
Git (optional, for cloning)
Installation
powershell
git clone https://github.com/YOUR-USERNAME/netpulse.git
cd netpulse
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
python app.py

Open http://127.0.0.1:5000 in your browser. Press Ctrl+C in the terminal to stop.

If PowerShell blocks activation, run Set-ExecutionPolicy -Scope Process RemoteSigned and activate again.

Usage
Tab	What it does
Overview	Simulated data. Pick a scenario from the dropdown to see how each fault looks.
Diagnostics	Enter a hostname or IP, then run Ping, Traceroute or DNS check.
Monitoring	Add devices to poll. Minimum interval is 30 seconds.
Reading traceroute results

A hop showing "No reply" does not prove packet loss. Many routers ignore or rate-limit these probes while still forwarding traffic. If later hops and the destination respond normally, the path is healthy.

Security and limitations
User input is validated as a hostname or IP address before use.
Only fixed commands (ping, tracert/traceroute, nslookup) run, with arguments passed as a list and no shell, so input cannot become an arbitrary command.
Nothing runs with administrator privileges.
The server listens on 127.0.0.1 only and is not meant to be exposed to a network.
No port scanning or packet interception. Only test hosts you are authorised to test.
Firewalls and corporate policies may block ICMP, which makes ping and traceroute fail even when the network is fine.
Monitoring data is kept in memory and is lost when the app stops.
Project structure
netpulse/
├── app.py            Flask backend: validation, diagnostics, simulation, monitoring
├── static/
│   └── index.html    Single-page interface
├── requirements.txt
└── README.md
Roadmap
[ ] PathPing
[ ] PCAP/PCAPNG analysis (Scapy)
[ ] Guided troubleshooting wizard
[ ] PDF incident reports
[ ] Compare two diagnostic sessions
[ ] Persistent storage for monitoring history
[ ] Troubleshooting playbook and guides
Troubleshooting
Problem	Fix
pip not recognised	Use python -m pip install -r requirements.txt
Port 5000 in use	Change port=5000 at the bottom of app.py
All pings fail	Try 127.0.0.1 first. If that works, ICMP is probably blocked on your network
License

MIT. See LICENSE.
