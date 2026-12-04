"""
PNETLab UNL Lab Parser
Membaca dan mem-parsing file lab (.unl / XML) menjadi struktur data Python/JSON
"""
import xml.etree.ElementTree as ET
from typing import Dict, List, Any

class LabParser:
    @staticmethod
    def parse_string(xml_content: str) -> Dict[str, Any]:
        """Parse XML string lab .unl"""
        root = ET.fromstring(xml_content)
        
        lab_info = {
            "name": root.attrib.get("name", ""),
            "id": root.attrib.get("id", ""),
            "version": root.attrib.get("version", "1"),
            "author": root.attrib.get("author", ""),
            "nodes": [],
            "networks": []
        }

        # Parse Topology Nodes
        nodes_elem = root.find("./topology/nodes")
        if nodes_elem is not None:
            for node in nodes_elem.findall("node"):
                node_data = {
                    "id": node.attrib.get("id"),
                    "name": node.attrib.get("name"),
                    "type": node.attrib.get("type"),
                    "template": node.attrib.get("template"),
                    "image": node.attrib.get("image", ""),
                    "console": node.attrib.get("console", "telnet"),
                    "cpu": node.attrib.get("cpu", "1"),
                    "ram": node.attrib.get("ram", "256"),
                    "interfaces": []
                }
                for iface in node.findall("interface"):
                    node_data["interfaces"].append({
                        "id": iface.attrib.get("id"),
                        "name": iface.attrib.get("name"),
                        "type": iface.attrib.get("type"),
                        "network_id": iface.attrib.get("network_id")
                    })
                lab_info["nodes"].append(node_data)

        # Parse Networks (Bridges, Cloud, NAT)
        net_elem = root.find("./topology/networks")
        if net_elem is not None:
            for net in net_elem.findall("network"):
                lab_info["networks"].append({
                    "id": net.attrib.get("id"),
                    "name": net.attrib.get("name"),
                    "type": net.attrib.get("type")
                })

        return lab_info

    @classmethod
    def parse_file(cls, filepath: str) -> Dict[str, Any]:
        with open(filepath, "r", encoding="utf-8") as f:
            return cls.parse_string(f.read())

