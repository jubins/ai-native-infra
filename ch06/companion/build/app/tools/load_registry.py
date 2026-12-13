"""Load registry/services/*.yaml into the capabilities table."""
import glob

import yaml

from common import db

if __name__ == "__main__":
    for path in sorted(glob.glob("/registry/services/*.yaml")):
        e = yaml.safe_load(open(path))
        db.execute("INSERT INTO capabilities (id, kind, owner, description, does_not, calls)"
                   " VALUES (%s,%s,%s,%s,%s,%s) ON CONFLICT (id) DO UPDATE SET kind=EXCLUDED.kind,"
                   " owner=EXCLUDED.owner, description=EXCLUDED.description,"
                   " does_not=EXCLUDED.does_not, calls=EXCLUDED.calls",
                   (e["id"], e["kind"], e["owner"], e["description"], e.get("does_not"), e.get("calls", [])))
        print(f"registry: {e['id']} (owner {e['owner']})")
