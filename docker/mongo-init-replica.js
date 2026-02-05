// Initialize a single-node replica set for local/dev so Mongo transactions work.
// Runs once when the data directory is empty.
try {
  rs.status()
} catch (e) {
  // When running with keyFile, access control is enabled; authenticate as root if available.
  try {
    const u = process.env.MONGO_INITDB_ROOT_USERNAME
    const p = process.env.MONGO_INITDB_ROOT_PASSWORD
    if (u && p) {
      db.getSiblingDB("admin").auth(u, p)
    }
  } catch (authErr) {
    // Ignore and try initiate anyway (works in no-auth init mode).
  }

  rs.initiate({
    _id: "rs0",
    // Use localhost so clients connecting via host port mapping (localhost:27017) work correctly.
    members: [{ _id: 0, host: "localhost:27017" }],
  })
}
