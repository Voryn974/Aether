"""Synthetic local model submission through the same review boundary as the GUI."""


def reviewed(api, request, feature="chat"):
    options = request.get("options", {})
    recipient = {key: request[key] for key in ("provider", "mode", "model", "prompt")}
    if "earlier" in request:
        recipient["earlier"] = request["earlier"]
    recipient.update(effort=options.get("effort", "default"), voice=options.get("voice", ""))
    grant = api(
        "cloud-approve",
        {"feature": feature, "recipients": [recipient], "round": False, "confirm": True},
    )
    return {**request, "feature": feature, "approval": grant["approvals"][0]}
