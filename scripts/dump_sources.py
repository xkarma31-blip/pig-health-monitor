#!/home/solrahk/.hermes/hermes-agent/venv/bin/python3
"""Dump raw sources for deep briefings (no truncation)."""
import sys, os
sys.path.insert(0, os.path.expanduser("~/pig-health-monitor/scripts"))
import monitor as m

OUT = "/home/solrahk/.hermes/cache/scratch/pigpulse_sources"
os.makedirs(OUT, exist_ok=True)

# Collaborative
g, e = m.fetch_gantt();  open(f"{OUT}/gantt.txt","w").write(g or f"ERR {e}")
c, e = m.fetch_checklist(); open(f"{OUT}/checklist.txt","w").write(c or f"ERR {e}")
cap, e = m.fetch_capstone(); open(f"{OUT}/capstone.txt","w").write(cap or f"ERR {e}")
od, e = m.fetch_onedrive(); open(f"{OUT}/onedrive.txt","w").write(od or f"ERR {e}")

# Local
for k, p in m.LOCAL_PATHS.items():
    t, e = m.fetch_local(p)
    open(f"{OUT}/{k}.txt","w").write(t or f"ERR {e}")

for f in sorted(os.listdir(OUT)):
    fp = os.path.join(OUT, f)
    print(f, os.path.getsize(fp), "chars")

print("ONEDRIVE_ERR:", e if od is None else "none")
