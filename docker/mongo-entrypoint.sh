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

# Ensure root user exists (idempotent).
mongosh --quiet --eval '
  const u = process.env.MONGO_INITDB_ROOT_USERNAME || "root"
  const p = process.env.MONGO_INITDB_ROOT_PASSWORD || "rootpassword"
  const admin = db.getSiblingDB("admin")

  try {
    admin.createUser({ user: u, pwd: p, roles: [{ role: "root", db: "admin" }] })
  } catch (e) {
    // Ignore duplicates (re-run) and ignore Unauthorized (means user likely exists already).
    if (
      e.codeName !== "DuplicateKey" &&
      e.code !== 11000 &&
      e.code !== 51003 && // User already exists
      !(String(e.message || "").includes("already exists")) &&
      e.codeName !== "Unauthorized"
    ) throw e
  }
'

ROOT_USER="${MONGO_INITDB_ROOT_USERNAME:-root}"
ROOT_PASS="${MONGO_INITDB_ROOT_PASSWORD:-rootpassword}"

# Initiate replica set (idempotent). With --auth enabled, this must be done with authentication.
mongosh --quiet -u "${ROOT_USER}" -p "${ROOT_PASS}" --authenticationDatabase admin --eval '
  try {
    rs.status().ok
  } catch (e) {
    const msg = String(e && (e.message || e))
    if (
      msg.includes("no replset config has been received") ||
      msg.includes("NotYetInitialized") ||
      msg.includes("not yet initialized")
    ) {
      rs.initiate({
        _id: process.env.REPLSET_NAME || "rs0",
        members: [{ _id: 0, host: "localhost:27017" }],
      })
    } else {
      throw e
    }
  }
'

# Wait until PRIMARY (helps clients using readPreference=primary on startup).
for i in {1..60}; do
  is_primary="$(
    mongosh --quiet -u "${ROOT_USER}" -p "${ROOT_PASS}" --authenticationDatabase admin \
      --eval "db.adminCommand({hello: 1}).isWritablePrimary ? 1 : 0" 2>/dev/null || true
  )"
  if [ "${is_primary}" = "1" ]; then break; fi
  sleep 1
done

wait "${mongo_pid}"
