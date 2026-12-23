import argparse
import datetime as dt
import json
import socket
import time
import urllib.parse
import urllib.request
from pathlib import Path

UTC = dt.timezone.utc
ECUADOR = dt.timezone(dt.timedelta(hours=-5))
NCO_API = "https://www.compraspublicas.gob.ec/ProcesoContratacion/compras/NCO/NCORetornaRegistros.cpe?lot=1"
NCO_DETAIL = "https://www.compraspublicas.gob.ec/ProcesoContratacion/compras/NCO/NCORegistroDetalle.cpe"
OCDS_SEARCH = "https://datosabiertos.compraspublicas.gob.ec/PLATAFORMA/api/search_ocds"
CODES = [
    "NIC-0260000410001-2026-00167",
    "NIC-0260000410001-2026-00174",
    "NIC-1865003500001-2026-00073",
]
COLUMNS = "tipo_necesidad codigo_contratacion fecha_publicacion provincia objeto_contratacion estado fecha_limite_propuesta url direccion_entrega contacto".split()


def now():
    utc = dt.datetime.now(UTC)
    return utc.isoformat(), utc.astimezone(ECUADOR).isoformat()


def dns_probe(host):
    started = time.monotonic()
    try:
        addresses = sorted({item[4][0] for item in socket.getaddrinfo(host, 443, type=socket.SOCK_STREAM)})
        return {
            "http": "not_applicable",
            "durationMs": round((time.monotonic() - started) * 1000),
            "addresses": addresses,
            "error": "",
        }
    except Exception as exc:
        return {
            "http": "not_applicable",
            "durationMs": round((time.monotonic() - started) * 1000),
            "addresses": [],
            "error": f"{type(exc).__name__}: {exc}",
        }


def nco_form(code="", state="", start=0, length=10):
    payload = {
        "sEcho": "1",
        "iDisplayStart": str(start),
        "iDisplayLength": str(length),
        "iColumns": str(len(COLUMNS)),
        "sSearch": "",
        "bRegex": "false",
        "sColumns": ",".join(COLUMNS),
        "iSortingCols": "1",
        "iSortCol_0": "1",
        "sSortDir_0": "desc",
    }
    for index, column in enumerate(COLUMNS):
        payload[f"mDataProp_{index}"] = column
        payload[f"bSearchable_{index}"] = "true"
        payload[f"bSortable_{index}"] = "true" if index == 1 else "false"
        payload[f"sSearch_{index}"] = code if index == 1 else state if index == 5 else ""
        payload[f"bRegex_{index}"] = "false"
    return urllib.parse.urlencode(payload).encode()


def post_json(url, body, timeout):
    started = time.monotonic()
    request = urllib.request.Request(
        url,
        data=body,
        headers={"Content-Type": "application/x-www-form-urlencoded"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            content_type = response.headers.get("Content-Type", "")
            text = response.read(8_000_001).decode("utf-8", "replace")
            data = json.loads(text)
            rows = data.get("data") if isinstance(data, dict) else None
            return {
                "http": response.status,
                "durationMs": round((time.monotonic() - started) * 1000),
                "contentType": content_type,
                "bytes": len(text.encode()),
                "jsonValid": True,
                "declared": int(data.get("iTotalDisplayRecords", 0)) if isinstance(data, dict) else None,
                "recovered": len(rows) if isinstance(rows, list) else 0,
                "samples": (rows or [])[:2],
                "error": "",
            }
    except Exception as exc:
        return {
            "http": getattr(getattr(exc, "code", None), "real", None),
            "durationMs": round((time.monotonic() - started) * 1000),
            "contentType": "",
            "bytes": 0,
            "jsonValid": False,
            "declared": None,
            "recovered": 0,
            "samples": [],
            "error": f"{type(exc).__name__}: {exc}",
        }


def get_probe(url, timeout):
    started = time.monotonic()
    request = urllib.request.Request(url, headers={"Accept": "application/json"}, method="GET")
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            content_type = response.headers.get("Content-Type", "")
            text = response.read(8_000_001).decode("utf-8", "replace")
            try:
                data = json.loads(text)
                json_valid = True
            except Exception:
                data = None
                json_valid = False
            rows = data.get("data") if isinstance(data, dict) else None
            return {
                "http": response.status,
                "durationMs": round((time.monotonic() - started) * 1000),
                "contentType": content_type,
                "bytes": len(text.encode()),
                "jsonValid": json_valid,
                "declared": data.get("total") if isinstance(data, dict) else None,
                "pages": data.get("pages") if isinstance(data, dict) else None,
                "recovered": len(rows) if isinstance(rows, list) else 0,
                "samples": (rows or [])[:2],
                "error": "",
            }
    except Exception as exc:
        return {
            "http": getattr(exc, "code", None),
            "durationMs": round((time.monotonic() - started) * 1000),
            "contentType": "",
            "bytes": 0,
            "jsonValid": False,
            "declared": None,
            "pages": None,
            "recovered": 0,
            "samples": [],
            "error": f"{type(exc).__name__}: {exc}",
        }


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", default="diagnostic")
    parser.add_argument("--timeout", type=int, default=12)
    args = parser.parse_args()
    utc, ecuador = now()
    result = {
        "utc": utc,
        "ecuador": ecuador,
        "dns": {
            "NCO": dns_probe("www.compraspublicas.gob.ec"),
            "OCDS": dns_probe("datosabiertos.compraspublicas.gob.ec"),
        },
        "nco": {
            "listing": post_json(NCO_API, nco_form("", "", 0, 10), args.timeout),
            "active384": post_json(NCO_API, nco_form("", "384", 0, 10), args.timeout),
            "final476": post_json(NCO_API, nco_form("", "476", 0, 10), args.timeout),
            "exact": {},
        },
        "ocds": {
            "search": {},
            "record": {"status": "PENDING_OCID", "http": None, "recovered": 0, "error": "No OCID confirmado"},
        },
    }
    for code in CODES:
        result["nco"]["exact"][code] = {
            "384": post_json(NCO_API, nco_form(code, "384", 0, 10), args.timeout),
            "476": post_json(NCO_API, nco_form(code, "476", 0, 10), args.timeout),
        }
    for code in CODES:
        query = urllib.parse.urlencode({"year": dt.datetime.now(ECUADOR).year, "search": code, "page": 1})
        result["ocds"]["search"][code] = get_probe(f"{OCDS_SEARCH}?{query}", args.timeout)

    output = Path(args.output)
    output.mkdir(parents=True, exist_ok=True)
    (output / "diagnostic.json").write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(result, ensure_ascii=False))


if __name__ == "__main__":
    main()
