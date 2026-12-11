conn = new Mongo();
db = conn.getDB("collab2");
db.domains.insertOne({"host": "test123123.localhost", "accesskey": "testaccesskey"})
db.responses.insertOne({"host": "test123123.localhost", "id":"123456", "pattern":".*", "responsebody": "", "responsecode": 200, "responseheaders": [{"key": "Content-Type", "value": "image/png"}, {"key": "Foo", "value": "bar"}], "priority": 2});

db.requests.createIndex({host: 1, timestamp: -1}, {name: "host_timestamp"});
db.requests.createIndex({host: 1, patternid: 1, timestamp: -1}, {name: "host_patternid_timestamp"});
db.dns_requests.createIndex({host: 1, timestamp: -1}, {name: "host_timestamp"});
db.smtp_requests.createIndex({host: 1, timestamp: -1}, {name: "host_timestamp"});
db.domains.createIndex({accesskey: 1}, {name: "accesskey_unique", unique: true});
db.responses.createIndex({host: 1}, {name: "host"});
db.dns_records.createIndex({host: 1}, {name: "host"});
db.dns_records.createIndex({host: 1, name: 1, type: 1}, {name: "host_name_type"});
