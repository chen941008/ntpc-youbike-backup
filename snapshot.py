import argparse
import json
import os
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.request import Request, urlopen


API_URL = (
    "https://data.ntpc.gov.tw/api/datasets/"
    "010E5B15-3823-4B20-B401-B1CF000550C5/json?page=0&size=5000"
)
PREFIX = "raw/ntpc-youbike2"
INTERVAL = timedelta(minutes=5)
REQUIRED_FIELDS = {"sno", "sna", "sarea", "lat", "lng", "sbi_quantity", "bemp", "act", "mday"}
# The feed lists 1,633 stations. A read during the city's hourly table refresh returns valid JSON
# that stops partway through the station list, so fewer rows than this means "fetch again".
MIN_STATIONS = 1600


class PartialResponse(ValueError):
    pass


def station_count(body):
    """Stations in a raw API page or a saved snapshot (bytes or str), without parsing it."""
    return body.count(b'"sno"' if isinstance(body, bytes) else '"sno"')


def utc_text(value):
    return value.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")


def parse_time(value):
    parsed = datetime.fromisoformat(value)
    if parsed.tzinfo is None:
        raise ValueError("Timestamp must include a UTC offset")
    return parsed.astimezone(timezone.utc)


def floor_slot(value):
    return value.replace(minute=value.minute // 5 * 5, second=0, microsecond=0)


def object_key(slot, prefix=PREFIX):
    return f"{prefix}/{slot:%Y/%m/%d/%H%M}Z.json"


def encode_snapshot(slot, fetched_at, raw_response):
    records = json.loads(raw_response)
    if not isinstance(records, list) or not 0 < len(records) < 5000:
        raise ValueError("Expected one non-empty API page below the 5000-record limit")
    if not all(isinstance(row, dict) and REQUIRED_FIELDS <= row.keys() for row in records):
        raise ValueError("API response is missing expected station fields")
    metadata = json.dumps({"snapshot_slot": utc_text(slot), "fetched_at": utc_text(fetched_at)})
    return (metadata[:-1] + ', "raw_response": ' + raw_response.strip() + "}\n").encode("utf-8")


def fetch_raw():
    request = Request(API_URL, headers={"Accept": "application/json", "Cache-Control": "no-cache"})
    with urlopen(request, timeout=20) as response:
        body = response.read()
    fetched_at, text = datetime.now(timezone.utc), body.decode("utf-8-sig")
    if station_count(text) < MIN_STATIONS:
        raise PartialResponse(f"{station_count(text)} stations, expected at least {MIN_STATIONS}")
    return fetched_at, text


def collect(s3, bucket, prefix, event_time, fetch=fetch_raw, clock=None):
    from botocore.exceptions import ClientError

    if clock is None:
        clock = lambda: datetime.now(timezone.utc)
    slot = floor_slot(event_time)
    key = object_key(slot, prefix)
    result = {"snapshot_slot": utc_text(slot), "s3_uri": f"s3://{bucket}/{key}"}
    try:
        s3.head_object(Bucket=bucket, Key=key)
    except ClientError as exc:
        if exc.response["ResponseMetadata"]["HTTPStatusCode"] != 404:
            raise
    else:
        return {**result, "status": "already_written"}

    if floor_slot(clock()) != slot:
        return {**result, "status": "missed_slot"}
    fetched_at, raw_response = fetch()
    if floor_slot(fetched_at) != slot:
        return {**result, "status": "missed_slot"}

    try:
        s3.put_object(
            Bucket=bucket, Key=key, Body=encode_snapshot(slot, fetched_at, raw_response),
            ContentType="application/json", IfNoneMatch="*",
        )
    except ClientError as exc:
        if exc.response["ResponseMetadata"]["HTTPStatusCode"] != 412:
            raise
        return {**result, "status": "already_written"}
    return {**result, "status": "written", "fetched_at": utc_text(fetched_at)}


def handler(event, context):
    import boto3

    result = collect(
        boto3.client("s3"), os.environ["SNAPSHOT_BUCKET"],
        PREFIX, parse_time(event["time"]),
    )
    print(json.dumps(result))
    return result


def main():
    parser = argparse.ArgumentParser(description="Save a complete official snapshot to a local sample file")
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    fetched_at, raw_response = fetch_raw()
    body = encode_snapshot(floor_slot(fetched_at), fetched_at, raw_response)
    with args.output.open("xb") as output:
        output.write(body)
    print(f"{utc_text(fetched_at)} {args.output}")


if __name__ == "__main__":
    main()
