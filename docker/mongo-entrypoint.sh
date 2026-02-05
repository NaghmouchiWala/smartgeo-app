#!/bin/bash
set -euo pipefail

KEYFILE_DIR="/data/keyfile"
KEYFILE_PATH="${KEYFILE_DIR}/mongo-keyfile"
MONGODB_UID="${MONGODB_UID:-999}"
MONGODB_GID="${MONGODB_GID:-999}"
REPLSET_NAME="${REPLSET_NAME:-rs0}"

# Generate/prepare keyfile (required for replica set when auth is enabled).
mkdir -p "${KEYFILE_DIR}"

if [ -e "${KEYFILE_PATH}" ] && [ ! -f "${KEYFILE_PATH}" ]; then
  rm -rf "${KEYFILE_PATH}"
fi

if [ ! -f "${KEYFILE_PATH}" ]; then
  head -c 756 /dev/urandom | base64 > "${KEYFILE_PATH}"
fi

chown "${MONGODB_UID}:${MONGODB_GID}" "${KEYFILE_PATH}"
chmod 400 "${KEYFILE_PATH}"

# Start mongod directly. We'll handle replica set initiation + root user creation here.
mongod --replSet "${REPLSET_NAME}" --keyFile "${KEYFILE_PATH}" --auth --bind_ip_all &
mongo_pid=$!

trap 'kill -TERM "${mongo_pid}" 2>/dev/null || true; wait "${mongo_pid}" 2>/dev/null || true' TERM INT

# Wait for mongod to accept connections.
for i in {1..60}; do
  if mongosh --quiet --eval "db.adminCommand({ping:1}).ok" >/dev/null 2>&1; then
    break
  fi
  sleep 1
done

# Initiate replica set (idempotent).
mongosh --quiet --eval '
  try {
    rs.status().ok
  } catch (e) {
    rs.initiate({
      _id: process.env.REPLSET_NAME || "rs0",
      members: [{ _id: 0, host: "localhost:27017" }],
    })
  }
'

# Wait until PRIMARY (helps clients using readPreference=primary on startup).
for i in {1..60}; do
  state="$(mongosh --quiet --eval "try { rs.status().myState } catch (e) { -1 }" 2>/dev/null || true)"
  if [ "${state}" = "1" ]; then break; fi
  sleep 1
done

# Ensure root user exists (idempotent).
mongosh --quiet --eval '
  const u = process.env.MONGO_INITDB_ROOT_USERNAME || "root"
  const p = process.env.MONGO_INITDB_ROOT_PASSWORD || "rootpassword"
  const admin = db.getSiblingDB("admin")

  try {
    admin.createUser({ user: u, pwd: p, roles: [{ role: "root", db: "admin" }] })
  } catch (e) {
    // Ignore duplicates (re-run) and ignore Unauthorized (means user likely exists already).
    if (e.codeName !== "DuplicateKey" && e.code !== 11000 && e.codeName !== "Unauthorized") throw e
  }
'

wait "${mongo_pid}"
