# Home Lab Network Setup
Router IP: 192.168.1.1 (OPNsense firewall).
Subnets:
- LAN: 192.168.1.0/24
- IoT: 192.168.10.0/24 (isolated VLAN 10)
- Guest: 192.168.20.0/24 (VLAN 20)
NAS server runs TrueNAS SCALE at 192.168.1.50 with 4x4TB RAID-Z2.