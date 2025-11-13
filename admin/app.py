from flask import Flask, request, jsonify
from pymongo import MongoClient # type: ignore
import hashlib
import base64
import os
from datetime import datetime, timezone
import re
import random
import string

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
        "pattern_id": get_value(data, "patternId")
    }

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
    search_regex = {"$regex": search, "$options": "i"}
    return {"$or": [{field: search_regex} for field in search_fields]}

def apply_pagination(cursor, limit, offset, before):
    if not (before or limit is not None or offset is not None):
        return cursor, None, None
    
    if offset:
        try:
            offset_int = int(offset)
            if offset_int < 0:
                return None, jsonify({"error": "offset must be non-negative"}), 400
            cursor = cursor.skip(offset_int)
        except (ValueError, TypeError):
            return None, jsonify({"error": "invalid offset parameter"}), 400
    
    if limit:
        try:
            limit_int = int(limit)
            if limit_int <= 0:
                return None, jsonify({"error": "limit must be positive"}), 400
            cursor = cursor.limit(limit_int)
        except (ValueError, TypeError):
            return None, jsonify({"error": "invalid limit parameter"}), 400
    
    return cursor, None, None

def process_timestamps(requests):
    for req in requests:
        if "timestamp" in req:
            req["timestamp"] = int(req["timestamp"].timestamp())

def determine_has_more(requests, total, limit, offset, before):
    if not (before or limit is not None or offset is not None):
        return False
    if limit:
        return (offset or 0) + len(requests) < total
    return len(requests) < total

def filter_requests_by_search(requests, search, search_fields, binary_fields=None):
    if not search or not requests:
        return requests
    
    search_lower = search.lower()
    filtered = []
    
    for req in requests:
        matches = False
        
        # Check text fields
        for field in search_fields:
            if field in req and search_lower in str(req[field]).lower():
                matches = True
                break
        
        # Check binary fields (base64 encoded strings)
        if not matches and binary_fields:
            for field in binary_fields:
                if field in req and isinstance(req[field], str):
                    try:
                        decoded = base64.b64decode(req[field]).decode("utf-8", errors="ignore")
                        if search_lower in decoded.lower():
                            matches = True
                            break
                    except:
                        if search_lower in req[field].lower():
                            matches = True
                            break
        
        if matches:
            filtered.append(req)
    
    return filtered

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
    domains_col.insert_one({"host": host, "accesskey": access_key})
    return jsonify({"accessKey": access_key, "host": host})

@app.route("/api/getDomain", methods=["POST"])
def get_domain():
    data = request.json
    access_key = get_value(data, "accessKey")
    domain = get_domain_by_key(access_key)
    if not domain:
        return jsonify({"error": "invalid access key"}), 403
    request_count_http = requests_col.count_documents({"host": domain["host"]})
    request_count_dns = dns_requests_col.count_documents({"host": domain["host"]})
    request_count_smtp = smtp_requests_col.count_documents({"host": domain["host"]})
    return jsonify({"host": domain["host"], "requestCountHttp": request_count_http, "requestCountDns": request_count_dns, "requestCountSmtp": request_count_smtp})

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
    params = parse_request_params(data)
    
    domain, error_response, status = validate_and_get_domain(params["access_key"])
    if error_response:
        return error_response, status
    
    if params["pattern_id"] and not config.get("supports_pattern_id", False):
        return jsonify({"requests": [], "total": 0, "hasMore": False})
    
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
    
    total = collection.count_documents(query)
    
    cursor = collection.find(query, {"_id": 0})
    sort_direction = -1 if (params["sort"] == "desc" or params["sort"] is None) else 1
    cursor = cursor.sort("timestamp", sort_direction)
    
    cursor, error_response, status = apply_pagination(
        cursor, params["limit"], params["offset"], params["before"]
    )
    if error_response:
        return error_response, status
    
    requests = list(cursor)
    
    process_func = config.get("process_result")
    if process_func:
        for req in requests:
            process_func(req)
    else:
        process_timestamps(requests)
    
    binary_fields = config.get("binary_fields", [])
    if params["search"] and requests and binary_fields:
        requests = filter_requests_by_search(
            requests, params["search"], config["search_fields"], binary_fields
        )
        if not (params["limit"] or params["offset"]):
            total = len(requests)
    
    has_more = determine_has_more(
        requests, total, params["limit"], params["offset"], params["before"]
    )
    
    return jsonify({
        "requests": requests,
        "total": total,
        "hasMore": has_more
    })

@app.route("/api/getRequests", methods=["POST"])
def get_requests():
    def process_http_result(req):
        if isinstance(req.get("rawrequest"), bytes):
            req["rawrequest"] = base64.b64encode(req["rawrequest"]).decode("utf-8")
        if "timestamp" in req:
            req["timestamp"] = int(req["timestamp"].timestamp())
    
    return get_requests_common(
        request.json,
        requests_col,
        {
            "search_fields": ["path", "method"],
            "binary_fields": ["rawrequest"],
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
        request.json,
        dns_requests_col,
        {
            "search_fields": ["qname", "qtype"],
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
        request.json,
        smtp_requests_col,
        {
            "search_fields": ["from", "to"],
            "binary_fields": ["data"],
            "supports_pattern_id": False,
            "process_result": process_smtp_result
        }
    )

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