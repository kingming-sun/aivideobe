from app.config import settings


def scan_bytes(data: bytes) -> None:
    if not settings.enable_clamav:
        return

    try:
        import clamd

        cd = clamd.ClamdNetworkSocket(settings.clamav_host, settings.clamav_port)
        result = cd.instream(data)
        if isinstance(result, dict):
            (_, status) = next(iter(result.values()))
            if status not in ("OK", None):
                raise ValueError("virus_detected")
    except ValueError:
        raise
    except Exception:
        return
