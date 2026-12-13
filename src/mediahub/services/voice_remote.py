"""Read-only bridge via existing configured ComputeNodeService."""
from .compute_node_service import ComputeNodeConnectionError


def query(service, node_id, mode, voice):
    node = service.find_node(node_id)
    if node is None or not node.enabled:
        raise ComputeNodeConnectionError("Ausgewählter Node fehlt oder ist deaktiviert.")
    result = service.client_for(node, timeout=30.0).voice_tools(mode, voice)
    # Settings could change while the background request is running.
    if service.find_node(node_id) != node:
        raise ComputeNodeConnectionError("Node-Konfiguration wurde geändert; erneut abfragen.")
    return result


def request_maintenance(service, node_id, plan):
    node = service.find_node(node_id)
    if node is None or not node.enabled:
        raise ComputeNodeConnectionError("Ausgewählter Node fehlt oder ist deaktiviert.")
    result = service.client_for(node, timeout=30.0).voice_maintenance_request(plan)
    if service.find_node(node_id) != node:
        raise ComputeNodeConnectionError("Node-Konfiguration geändert; Auftrag auf dem ursprünglichen Node prüfen.")
    return result


def format_status(data):
    lines = ["Remote-Node: " + str(data["node_id"]), "Profil: " + data["mode"].upper(),
             "Gewünschte Stimme (nicht aktiviert): " + data["preferred_voice"],
             "CPU erkannt: " + str(data["cpu_detected"]),
             "NVIDIA erkannt: " + str(data["nvidia_detected"]) + " | " + ", ".join(data["nvidia_names"]),
             "CUDA-Inferenz: nicht geprüft", "Python-Datei vorhanden: " + str(data["python_present"]),
             "Legacy-DEV-Runtime-Verzeichnis vorhanden (kein Funktionsnachweis): " + str(data["legacy_runtime_directory_present"]),
             "Verwaltung belegt: " + str(data["busy"]), "Inventarfehler: " + str(data["inventory_errors"]), ""]
    for key, profile in data["managed_profiles"].items():
        lines.append(f"{key}: {profile['receipt']} | Python vorhanden: {profile['python_present']} | Inferenz nicht geprüft")
    if data["legacy_models"]:
        lines.append("Bisheriger DEV-Modellbestand (nicht verwaltete Dateien):")
        lines.extend(f"  {row['key']}: {row['status']}" for row in data["legacy_models"])
    lines.extend(["", "Modellgruppen (einzeln angezeigt, derzeit gemeinsam installiert):"])
    for group in data["model_groups"]:
        lines.append(f"{group['id']} – {group['bytes']/1000000:.2f} MB")
        lines.extend(f"  {row['key']}: {row['status']}" for row in group["files"])
    lines.extend(["", "Verbraucher: " + (", ".join(data["owners"]) or "keine" if data["owners"] is not None else "unbekannt"),
                  "Aktive Bindung: " + str(data["bound"]), "Eigentum: " + str(data["ownership"]),
                  "Installationsvorschau (vollständiges Bundle, ohne Python):"])
    for p in data["packages"]:
        lines.append(f"{p['display_name']}: {p['package_bytes']/1000000:.2f} MB | {', '.join(p['depends_on'])} | {p['rights_review']}")
    lines.extend([f"Gesamt: {(data['package_bytes']+data['model_bytes'])/1000000:.2f} MB (Cache nicht geprüft)",
                  "Installation gesperrt: " + ", ".join(data["blocked_reasons"]),
                  "Entfernung gesperrt: Node muss gestoppt sein; Bestätigung und vollständige Besitzprüfung erforderlich."])
    maintenance = data.get("maintenance_request", {})
    lines.extend(["", "Privater Wartungsauftrag: " + str(maintenance.get("state", "nicht verfügbar")),
                  ("Kontrollierter automatischer Neustart für diesen privaten Auftrag lokal freigegeben."
                   if maintenance.get("auto_restart_approved") is True else
                   "Ausführung nur nach lokalem Node-Stopp und lokaler Bestätigung; kein automatischer Neustart.")])
    return "\n".join(lines)
