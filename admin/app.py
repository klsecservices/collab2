from flask import Flask, request, jsonify
from pymongo import MongoClient, ASCENDING, DESCENDING # type: ignore
from pymongo.errors import OperationFailure # type: ignore
from bson import ObjectId # type: ignore
from bson.errors import InvalidId # type: ignore
import hashlib
import base64
import os
from datetime import datetime, timezone
import re
import random
import string
import threading

rand_string = lambda n: ''.join(random.choices(string.ascii_lowercase + string.digits, k=n))

app = Flask(__name__)

client = MongoClient("mongodb://db:27017/")
db = client["collab2"]
requests_col = db["requests"]
dns_requests_col = db["dns_requests"]
smtp_requests_col = db["smtp_requests"]
responses_col = db["responses"]
domains_col = db["domains"]
dns_records_col = db["dns_records"]
base_domain = os.getenv("BASE_DOMAIN")

DEFAULT_LIMIT = 100
MAX_LIMIT = 500

def get_value(data, key):
    value = data.get(key)
    if isinstance(value, str) or isinstance(value, int) or isinstance(value, bool):
        return value
    return None

def verify_response_headers(headers):
    if not isinstance(headers, list):
        return []
    for header in headers:
        if not isinstance(header, dict):
            return []
        if "key" not in header or "value" not in header:
            return []
        if not isinstance(header["key"], str) or not isinstance(header["value"], str):
            return []
        if len(header.keys()) != 2:
            return []
    return headers

def generate_access_key():
    return base64.urlsafe_b64encode(os.urandom(32)).decode("utf-8")

def get_domain_by_key(access_key):
    return domains_col.find_one({"accesskey": access_key})

def parse_request_params(data):
    return {
        "access_key": get_value(data, "accessKey"),
        "after": get_value(data, "after"),
        "before": get_value(data, "before"),
        "limit": get_value(data, "limit"),
        "offset": get_value(data, "offset"),
        "search": get_value(data, "search"),
        "sort": get_value(data, "sort"),
        "pattern_id": get_value(data, "patternId"),
        "include_total": bool(get_value(data, "includeTotal")),
        "include_body": bool(get_value(data, "includeBody")),
        "count_only": bool(get_value(data, "countOnly")),
    }


def ttl_expire_after_seconds():
    raw = os.getenv("REQUEST_TTL_DAYS", "0")
    try:
        days = int(raw)
    except (TypeError, ValueError):
        return 0
    if days <= 0:
        return 0
    return days * 24 * 3600


def ensure_indexes():
    def create(coll, keys, **kwargs):
        try:
            coll.create_index(keys, **kwargs)
        except OperationFailure as exc:
            print(f"index on {coll.name}: {exc}")

    create(requests_col, [("host", ASCENDING), ("timestamp", DESCENDING)], name="host_timestamp")
    create(
        requests_col,
        [("host", ASCENDING), ("patternid", ASCENDING), ("timestamp", DESCENDING)],
        name="host_patternid_timestamp",
    )
    create(dns_requests_col, [("host", ASCENDING), ("timestamp", DESCENDING)], name="host_timestamp")
    create(smtp_requests_col, [("host", ASCENDING), ("timestamp", DESCENDING)], name="host_timestamp")
    create(domains_col, [("accesskey", ASCENDING)], name="accesskey_unique", unique=True)
    create(responses_col, [("host", ASCENDING)], name="host")
    create(dns_records_col, [("host", ASCENDING)], name="host")
    create(
        dns_records_col,
        [("host", ASCENDING), ("name", ASCENDING), ("type", ASCENDING)],
        name="host_name_type",
    )
    expire = ttl_expire_after_seconds()
    if expire > 0:
        for coll in (requests_col, dns_requests_col, smtp_requests_col):
            create(coll, [("timestamp", ASCENDING)], name="timestamp_ttl", expireAfterSeconds=expire)
    else:
        for coll in (requests_col, dns_requests_col, smtp_requests_col):
            try:
                coll.drop_index("timestamp_ttl")
            except OperationFailure:
                pass


def backfill_domain_counts():
    for domain in domains_col.find({"requestCountsReady": {"$ne": True}}):
        host = domain.get("host")
        if not host:
            continue
        http_count = requests_col.count_documents({"host": host})
        dns_count = dns_requests_col.count_documents({"host": host})
        smtp_count = smtp_requests_col.count_documents({"host": host})
        domains_col.update_one(
            {"_id": domain["_id"], "requestCountsReady": {"$ne": True}},
            {
                "$set": {
                    "requestCountHttp": http_count,
                    "requestCountDns": dns_count,
                    "requestCountSmtp": smtp_count,
                    "requestCountsReady": True,
                }
            },
        )


def init_db():
    ensure_indexes()
    threading.Thread(target=backfill_domain_counts, daemon=True).start()


init_db()

def validate_and_get_domain(access_key):
    domain = get_domain_by_key(access_key)
    if not domain:
        return None, jsonify({"error": "invalid access key"}), 403
    return domain, None, None

def validate_time_params(after, before):
    if after and before:
        return jsonify({"error": "cannot specify both 'after' and 'before' parameters"}), 400
    return None, None

def build_time_query(after, before):
    query = {}
    if after:
        try:
            after_datetime = datetime.fromtimestamp(int(after), timezone.utc)
            query["timestamp"] = {"$gt": after_datetime}
        except ValueError:
            return None, jsonify({"error": "invalid after parameter"}), 400
    elif before:
        try:
            before_datetime = datetime.fromtimestamp(int(before), timezone.utc)
            query["timestamp"] = {"$lt": before_datetime}
        except ValueError:
            return None, jsonify({"error": "invalid before parameter"}), 400
    return query, None, None

def build_search_query(search, search_fields):
    if not search:
        return {}
    escaped = re.escape(str(search))
    search_regex = {"$regex": escaped}
    return {"$or": [{field: search_regex} for field in search_fields]}


def normalize_limit(limit):
    if limit is None or limit is False:
        return DEFAULT_LIMIT, None, None
    try:
        limit_int = int(limit)
    except (ValueError, TypeError):
        return None, jsonify({"error": "invalid limit parameter"}), 400
    if limit_int <= 0:
        return None, jsonify({"error": "limit must be positive"}), 400
    return min(limit_int, MAX_LIMIT), None, None


def apply_pagination(cursor, limit, offset):
    if offset:
        try:
            offset_int = int(offset)
            if offset_int < 0:
                return None, jsonify({"error": "offset must be non-negative"}), 400
            cursor = cursor.skip(offset_int)
        except (ValueError, TypeError):
            return None, jsonify({"error": "invalid offset parameter"}), 400

    cursor = cursor.limit(limit + 1)
    return cursor, None, None

def process_timestamps(requests):
    for req in requests:
        ts = req.get("timestamp")
        if hasattr(ts, "timestamp"):
            req["timestamp"] = int(ts.timestamp())

def list_projection(config, include_body, count_only):
    if count_only:
        return {"timestamp": 1}
    projection = {"host": 1, "timestamp": 1, "userip": 1}
    for field in config.get("list_fields", []):
        projection[field] = 1
    if include_body:
        for field in config.get("binary_fields", []):
            projection[field] = 1
    return projection


def attach_id(req):
    if "_id" in req:
        req["id"] = str(req["_id"])
        del req["_id"]
    return req

@app.route("/api/createDomain", methods=["POST"])
def create_domain():
    data = request.json
    host = get_value(data, "host")
    if host == "" or host == None:
        host = rand_string(16)
    if not re.match(r"^[a-zA-Z0-9_-]+$", host) or host.startswith("_") or host == "www":
        return jsonify({"error": "invalid host"}), 400
    host = host.lower() + "." + base_domain
    if domains_col.find_one({"host": host}):
        return jsonify({"error": "domain already exists"}), 403
    access_key = generate_access_key()
    domains_col.insert_one({
        "host": host,
        "accesskey": access_key,
        "requestCountHttp": 0,
        "requestCountDns": 0,
        "requestCountSmtp": 0,
        "requestCountsReady": True,
    })
    return jsonify({"accessKey": access_key, "host": host})

@app.route("/api/getDomain", methods=["POST"])
def get_domain():
    data = request.json
    access_key = get_value(data, "accessKey")
    domain = get_domain_by_key(access_key)
    if not domain:
        return jsonify({"error": "invalid access key"}), 403
    if not domain.get("requestCountsReady"):
        host = domain["host"]
        http_count = requests_col.count_documents({"host": host})
        dns_count = dns_requests_col.count_documents({"host": host})
        smtp_count = smtp_requests_col.count_documents({"host": host})
        domains_col.update_one(
            {"_id": domain["_id"], "requestCountsReady": {"$ne": True}},
            {
                "$set": {
                    "requestCountHttp": http_count,
                    "requestCountDns": dns_count,
                    "requestCountSmtp": smtp_count,
                    "requestCountsReady": True,
                }
            },
        )
        domain["requestCountHttp"] = http_count
        domain["requestCountDns"] = dns_count
        domain["requestCountSmtp"] = smtp_count
    return jsonify({
        "host": domain["host"],
        "requestCountHttp": domain.get("requestCountHttp", 0),
        "requestCountDns": domain.get("requestCountDns", 0),
        "requestCountSmtp": domain.get("requestCountSmtp", 0),
    })

def get_requests_common(data, collection, config):
    """
    Common function to get requests with pagination and search.
    
    Args:
        data: Request JSON data
        collection: MongoDB collection to query
        config: Configuration dict with:
            - search_fields: List of fields to search in MongoDB
            - binary_fields: List of binary fields to search after decoding (optional)
            - supports_pattern_id: Whether pattern_id is supported
            - process_result: Function to process each result (optional)
    
    Returns:
        JSON response with requests, total, and hasMore
    """
    params = parse_request_params(data or {})
    
    domain, error_response, status = validate_and_get_domain(params["access_key"])
    if error_response:
        return error_response, status
    
    if params["pattern_id"] and not config.get("supports_pattern_id", False):
        return jsonify({"requests": [], "hasMore": False})
    
    error_response, status = validate_time_params(params["after"], params["before"])
    if error_response:
        return error_response, status
    
    query = {"host": domain["host"]}
    
    time_query, error_response, status = build_time_query(params["after"], params["before"])
    if error_response:
        return error_response, status
    query.update(time_query)
    
    if params["pattern_id"] and config.get("supports_pattern_id", False):
        query["patternid"] = params["pattern_id"]
    
    search_query = build_search_query(params["search"], config["search_fields"])
    if search_query:
        query.update(search_query)

    limit, error_response, status = normalize_limit(params["limit"])
    if error_response:
        return error_response, status

    total = None
    if params["include_total"]:
        total = collection.count_documents(query)

    projection = list_projection(config, params["include_body"], params["count_only"])
    cursor = collection.find(query, projection)
    sort_direction = -1 if (params["sort"] == "desc" or params["sort"] is None) else 1
    cursor = cursor.sort("timestamp", sort_direction)

    cursor, error_response, status = apply_pagination(
        cursor, limit, params["offset"]
    )
    if error_response:
        return error_response, status

    requests = list(cursor)
    has_more = len(requests) > limit
    if has_more:
        requests = requests[:limit]

    if not params["count_only"]:
        process_func = config.get("process_result")
        if process_func:
            for req in requests:
                process_func(req)
        else:
            process_timestamps(requests)
    else:
        process_timestamps(requests)

    for req in requests:
        attach_id(req)

    payload = {
        "requests": requests,
        "hasMore": has_more,
    }
    if total is not None:
        payload["total"] = total
    return jsonify(payload)

@app.route("/api/getRequests", methods=["POST"])
def get_requests():
    def process_http_result(req):
        if isinstance(req.get("rawrequest"), bytes):
            req["rawrequest"] = base64.b64encode(req["rawrequest"]).decode("utf-8")
        if "timestamp" in req:
            req["timestamp"] = int(req["timestamp"].timestamp())
    
    return get_requests_common(
        request.json or {},
        requests_col,
        {
            "search_fields": ["path", "method"],
            "binary_fields": ["rawrequest"],
            "list_fields": ["path", "method", "patternid"],
            "supports_pattern_id": True,
            "process_result": process_http_result
        }
    )

@app.route("/api/getDNSRequests", methods=["POST"])
def get_dns_requests():
    def process_dns_result(req):
        if "timestamp" in req:
            req["timestamp"] = int(req["timestamp"].timestamp())

    return get_requests_common(
        request.json or {},
        dns_requests_col,
        {
            "search_fields": ["qname", "qtype"],
            "list_fields": ["qname", "qtype"],
            "supports_pattern_id": False,
            "process_result": process_dns_result
        }
    )

@app.route("/api/getSMTPRequests", methods=["POST"])
def get_smtp_requests():
    def process_smtp_result(req):
        if "timestamp" in req:
            req["timestamp"] = int(req["timestamp"].timestamp())
        if isinstance(req.get("data"), bytes):
            req["data"] = base64.b64encode(req["data"]).decode("utf-8")
    
    return get_requests_common(
        request.json or {},
        smtp_requests_col,
        {
            "search_fields": ["from", "to"],
            "binary_fields": ["data"],
            "list_fields": ["from", "to"],
            "supports_pattern_id": False,
            "process_result": process_smtp_result
        }
    )

DETAIL_COLLECTIONS = {
    "http": (requests_col, "rawrequest"),
    "dns": (dns_requests_col, None),
    "smtp": (smtp_requests_col, "data"),
}

@app.route("/api/getRequestDetail", methods=["POST"])
def get_request_detail():
    data = request.json or {}
    access_key = get_value(data, "accessKey")
    request_id = get_value(data, "id")
    req_type = get_value(data, "type")
    domain, error_response, status = validate_and_get_domain(access_key)
    if error_response:
        return error_response, status
    if not request_id or req_type not in DETAIL_COLLECTIONS:
        return jsonify({"error": "invalid request"}), 400
    collection, binary_field = DETAIL_COLLECTIONS[req_type]
    try:
        oid = ObjectId(request_id)
    except (InvalidId, TypeError):
        return jsonify({"error": "invalid id"}), 400
    doc = collection.find_one({"_id": oid, "host": domain["host"]})
    if not doc:
        return jsonify({"error": "not found"}), 404
    attach_id(doc)
    if "timestamp" in doc:
        doc["timestamp"] = int(doc["timestamp"].timestamp())
    if binary_field and isinstance(doc.get(binary_field), bytes):
        doc[binary_field] = base64.b64encode(doc[binary_field]).decode("utf-8")
    return jsonify(doc)

@app.route("/api/getPatterns", methods=["POST"])
def get_patterns():
    data = request.json
    access_key = get_value(data, "accessKey")
    domain = get_domain_by_key(access_key)
    if not domain:
        return jsonify({"error": "invalid access key"}), 403
    patterns = list(responses_col.find({"host": domain["host"]}, {"_id": 0}))
    return jsonify(patterns)

@app.route("/api/updatePattern", methods=["POST"])
def update_pattern():
    data = request.json
    access_key = get_value(data, "accessKey")
    
    response_data = data.get("response")
    if not response_data:
        return jsonify({"error": "invalid request"}), 400
    
    pattern_id = get_value(response_data, "id")
    if not pattern_id:
        return jsonify({"error": "invalid request"}), 400
    
    domain = get_domain_by_key(access_key)
    if not domain:
        return jsonify({"error": "invalid access key or host mismatch"}), 403
    
    fields_to_update = ["pattern", "priority", "responsebody", "responsecode", "externalHandler"]
    update_data = {field: get_value(response_data, field) for field in fields_to_update if field in response_data}
    unset_data = {field: 1 for field in fields_to_update if field not in response_data}
    if "responseheaders" in response_data:
        update_data["responseheaders"] = verify_response_headers(response_data["responseheaders"])
    else:
        unset_data["responseheaders"] = 1
        
    update_result = responses_col.update_one({"id": pattern_id, "host": domain["host"]}, {"$set": update_data, "$unset": unset_data})
    return jsonify({"success": update_result.modified_count > 0})

@app.route("/api/createPattern", methods=["POST"])
def create_pattern():
    data = request.json
    access_key = get_value(data, "accessKey")
    domain = get_domain_by_key(access_key)
    if not domain:
        return jsonify({"error": "invalid access key"}), 403
    pattern_id = hashlib.sha256(os.urandom(16)).hexdigest()
    new_pattern = {
        "host": domain["host"],
        "id": pattern_id,
        "pattern": ".*",
        "priority": 0,
        "responsebody": "",
        "responsecode": 200,
        "responseheaders": [{"key": "Content-Type", "value": "text/html"}]
    }
    responses_col.insert_one(new_pattern)
    del new_pattern["_id"]
    return jsonify(new_pattern)

@app.route("/api/deletePattern", methods=["POST"])
def delete_pattern():
    data = request.json
    access_key = get_value(data, "accessKey")
    pattern_id = get_value(data, "id")
    domain = get_domain_by_key(access_key)
    if not domain:
        return jsonify({"error": "invalid access key"}), 403
    delete_result = responses_col.delete_one({"id": pattern_id, "host": domain["host"]})
    return jsonify({"success": delete_result.deleted_count > 0})

@app.route("/api/getDnsRecords", methods=["POST"])
def get_dns_records():
    data = request.json
    access_key = get_value(data, "accessKey")
    domain = get_domain_by_key(access_key)
    if not domain:
        return jsonify({"error": "invalid access key"}), 403
    records = list(dns_records_col.find({"host": domain["host"]}, {"_id": 0}))
    return jsonify(records)

@app.route("/api/createDnsRecord", methods=["POST"])
def create_dns_record():
    data = request.json
    access_key = get_value(data, "accessKey")
    domain = get_domain_by_key(access_key)
    if not domain:
        return jsonify({"error": "invalid access key"}), 403
    record = {
        "host": domain["host"],
        "responsetype": "static",
        "id": hashlib.sha256(os.urandom(16)).hexdigest(),
        "name": "@",
        "value": "",
        "ttl": "3600",
        "type": "TXT"
    }
    dns_records_col.insert_one(record)
    del record["_id"]
    return jsonify(record)

@app.route("/api/updateDnsRecord", methods=["POST"])
def update_dns_record():
    data = request.json
    access_key = get_value(data, "accessKey")
    
    record = data.get("record")
    if not record:
        return jsonify({"error": "invalid request"}), 400
    
    record_id = get_value(record, "id")
    if not record_id:
        return jsonify({"error": "invalid request"}), 400
    
    domain = get_domain_by_key(access_key)
    if not domain:
        return jsonify({"error": "invalid access key"}), 403
    
    if "responsetype" not in record:
        record["responsetype"] = "static"
    
    if record["responsetype"] == "static":
        fields_to_update = ["name", "value", "ttl", "type", "responsetype"]
    elif record["responsetype"] == "rebind":
        fields_to_update = ["name", "value1", "value2", "type", "responsetype"]
    else:
        return jsonify({"error": "invalid request"}), 400

    update_data = {field: get_value(record, field) for field in fields_to_update if field in record}
    unset_data = {field: 1 for field in fields_to_update if field not in record}
    update_result = dns_records_col.update_one({"id": record_id, "host": domain["host"]}, {"$set": update_data, "$unset": unset_data})
    return jsonify({"success": update_result.modified_count > 0})

@app.route("/api/deleteDnsRecord", methods=["POST"])
def delete_dns_record():
    data = request.json
    access_key = get_value(data, "accessKey")
    record_id = get_value(data, "id")
    domain = get_domain_by_key(access_key)
    if not domain:
        return jsonify({"error": "invalid access key"}), 403
    delete_result = dns_records_col.delete_one({"id": record_id, "host": domain["host"]})
    return jsonify({"success": delete_result.deleted_count > 0})

if __name__ == "__main__":
    app.run(debug=False)