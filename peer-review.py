"""
peer_review_app.py  —  Streamlit UI for peer-review setup
Run with:  streamlit run peer_review_app.py

Project layout (~/dev/peer-review/):
  peer_review_app.py   — this file
  config.json          — base folder path; edit each semester
  requirements.txt     — pip dependencies
  ~/canvas-secrets.key — Canvas token on line 2 (outside the project)
"""

import csv
import io
import json
import random
import re
from pathlib import Path

import requests
import streamlit as st

# ── Load credentials ─────────────────────────────────────────────────────────

_secrets_path = Path.home() / "canvas-secrets.key"
try:
    _lines = _secrets_path.read_text().splitlines()
    CANVAS_TOKEN = _lines[1].strip() if len(_lines) > 1 else ""
except FileNotFoundError:
    CANVAS_TOKEN = ""

CANVAS_BASE = "https://sdccd.instructure.com"

# ── Load config ───────────────────────────────────────────────────────────────

_config_path = Path(__file__).parent / "config.json"
try:
    _config     = json.loads(_config_path.read_text())
    BASE_FOLDER = Path(_config.get("base_folder", "")).expanduser().resolve()
except (FileNotFoundError, json.JSONDecodeError):
    BASE_FOLDER = Path.home()

# ── Filename pattern (Canvas bulk-download) ───────────────────────────────────

FILENAME_RE = re.compile(
    r"^(?P<login>.+?)_(?P<canvas_id>\d+)_(?P<attachment_id>\d+)_(?P<title>.+?)(?P<ext>\.pdf|\.docx)$",
    re.IGNORECASE,
)

# ── Page config ───────────────────────────────────────────────────────────────

st.set_page_config(
    page_title="Peer Review Setup",
    page_icon="📋",
    layout="centered",
)

st.markdown("""
<style>
  @import url('https://fonts.googleapis.com/css2?family=Libre+Baskerville:ital,wght@0,400;0,700;1,400&family=Source+Code+Pro:wght@400;600&display=swap');

  html, body, [class*="css"] { font-family: 'Libre Baskerville', Georgia, serif; }

  .page-header {
    background: linear-gradient(135deg, #1e3a5f 0%, #2d6a9f 60%, #10b981 100%);
    color: #fff;
    padding: 2rem 2.5rem 1.6rem;
    border-radius: 12px;
    margin-bottom: 2rem;
  }
  .page-header h1 { margin: 0 0 .3rem 0; font-size: 1.9rem; letter-spacing: .03em; font-weight: 700; }
  .page-header p  { margin: 0; opacity: .85; font-size: .95rem; }

  .section-label {
    font-size: .72rem; font-weight: 700; letter-spacing: .12em;
    text-transform: uppercase; color: #2d6a9f; margin: 1.6rem 0 .4rem;
  }

  .assign-table { width: 100%; border-collapse: collapse; font-size: .92rem; margin-top: .5rem; }
  .assign-table th {
    background: #1e3a5f; color: #f0c040; padding: 10px 14px;
    text-align: left; letter-spacing: .06em; font-size: .78rem; text-transform: uppercase;
  }
  .assign-table td { padding: 9px 14px; border-bottom: 1px solid #e2e8f0; color: #1e293b; }
  .assign-table tr:nth-child(even) td { background: #f8fafc; }

  .badge {
    background: #1e3a5f; color: #f0c040; font-weight: 700;
    padding: 2px 11px; border-radius: 20px; font-size: .9rem;
    font-family: 'Source Code Pro', monospace;
  }

  .stDownloadButton > button {
    background: #1e3a5f !important; color: #f0c040 !important;
    border: none !important; font-family: 'Libre Baskerville', serif !important;
    font-weight: 700 !important; letter-spacing: .04em !important;
    padding: .55rem 1.4rem !important; border-radius: 8px !important;
  }
  .stDownloadButton > button:hover { background: #2d6a9f !important; color: #fff !important; }

  div[data-testid="stButton"] > button[kind="primary"] {
    background: #10b981 !important; color: #fff !important; border: none !important;
    font-family: 'Libre Baskerville', serif !important; font-weight: 700 !important;
    font-size: 1rem !important; padding: .65rem 2rem !important;
    border-radius: 8px !important; width: 100%;
  }

  .config-warn {
    background: #fef3c7; border-left: 4px solid #f0c040;
    padding: 12px 16px; border-radius: 0 8px 8px 0;
    font-size: .88rem; color: #78350f; margin-bottom: 1rem;
  }
</style>
""", unsafe_allow_html=True)

# ── Header ────────────────────────────────────────────────────────────────────

st.markdown("""
<div class="page-header">
  <h1>📋 Peer Review Setup</h1>
  <p>Catalogue submissions, number files, and assign peer reviewers — ready for Canvas.</p>
</div>
""", unsafe_allow_html=True)

# ── Token warning ─────────────────────────────────────────────────────────────

if not CANVAS_TOKEN:
    st.markdown("""
    <div class="config-warn">
      <strong>No Canvas token found.</strong>
      Expected at line 2 of <code>~/canvas-secrets.key</code>.
    </div>
    """, unsafe_allow_html=True)

# ── Canvas helpers ────────────────────────────────────────────────────────────

def api_headers():
    return {"Authorization": f"Bearer {CANVAS_TOKEN}"}


@st.cache_data(show_spinner=False)
def fetch_student_names(course_id: str) -> dict:
    """Returns { canvas_id_str: (first_name, last_name) } for all students in the course."""
    lookup = {}
    url    = f"{CANVAS_BASE}/api/v1/courses/{course_id}/students"
    params = {"per_page": 100}
    while url:
        resp = requests.get(url, headers=api_headers(), params=params, timeout=10)
        if resp.status_code != 200:
            raise RuntimeError(
                f"Canvas API error (HTTP {resp.status_code})\n{resp.text}\n\n"
                "Check the course ID and that the token has not expired."
            )
        for user in resp.json():
            uid   = str(user.get("id", ""))
            name  = user.get("sortable_name") or user.get("name", "")
            parts = [p.strip() for p in name.split(",", 1)]
            last  = parts[0] if parts else "Unknown"
            first = parts[1] if len(parts) > 1 else ""
            lookup[uid] = (first, last)
        url, params = None, {}
        for part in resp.headers.get("Link", "").split(","):
            if 'rel="next"' in part:
                url = part.split(";")[0].strip().strip("<>")
    return lookup

# ── Derangement ───────────────────────────────────────────────────────────────

def make_derangement(items: list, seed=None) -> list:
    """Shuffles so no element stays in its original position."""
    rng    = random.Random(seed)
    result = items[:]
    for _ in range(1000):
        rng.shuffle(result)
        if all(result[i] != items[i] for i in range(len(items))):
            return result
    return items[1:] + items[:1]   # guaranteed cyclic fallback

# ── Output builders ───────────────────────────────────────────────────────────

def build_csv(records: list) -> str:
    lookup = {r["number"]: r for r in records}
    buf    = io.StringIO()
    fields = [
        "number", "last_name", "first_name", "canvas_id",
        "original_file", "new_filename", "title",
        "review_number", "review_last_name", "review_first_name",
    ]
    writer = csv.DictWriter(buf, fieldnames=fields)
    writer.writeheader()
    for rec in records:
        rv = lookup[rec["review_number"]]
        writer.writerow({
            "number":             rec["number"],
            "last_name":          rec["last_name"],
            "first_name":         rec["first_name"],
            "canvas_id":          rec["canvas_id"],
            "original_file":      rec["original_file"],
            "new_filename":       rec["new_filename"],
            "title":              rec["title"],
            "review_number":      rec["review_number"],
            "review_last_name":   rv["last_name"],
            "review_first_name":  rv["first_name"],
        })
    return buf.getvalue()


def build_canvas_html(records: list) -> str:
    lookup = {r["number"]: r for r in records}
    rows   = ""
    for i, rec in enumerate(sorted(records, key=lambda r: (r["last_name"], r["first_name"]))):
        stripe = ' style="background:#f8fafc;"' if i % 2 else ""
        rows += f"""
      <tr{stripe}>
        <td style="padding:10px 16px;border-bottom:1px solid #e2e8f0;font-weight:600;color:#1e3a5f;">
          {rec['last_name']}, {rec['first_name']}
        </td>
        <td style="padding:10px 16px;border-bottom:1px solid #e2e8f0;text-align:center;">
          <span style="background:#1e3a5f;color:#f0c040;font-weight:700;font-size:1.1em;
                       padding:4px 14px;border-radius:20px;letter-spacing:.05em;">
            #{rec['review_number']}
          </span>
        </td>
      </tr>"""

    return f"""<div style="font-family:Georgia,serif;max-width:700px;margin:0 auto;">
  <div style="background:linear-gradient(135deg,#1e3a5f 0%,#2d6a9f 60%,#10b981 100%);
              padding:28px 32px;border-radius:12px 12px 0 0;color:#fff;">
    <h2 style="margin:0 0 6px 0;font-size:1.5em;letter-spacing:.03em;">📋 Peer Review Assignments</h2>
    <p style="margin:0;opacity:.85;font-size:.95em;">
      Find your name and download your assigned file from the course files area.
    </p>
  </div>
  <div style="background:#fdf8e1;border-left:5px solid #f0c040;padding:14px 20px;">
    <strong style="color:#1e3a5f;">📌 Instructions:</strong>
    <span style="color:#333;"> Download the file matching your assigned number, read it
    carefully, and submit your peer review by the due date.</span>
  </div>
  <table style="width:100%;border-collapse:collapse;background:#fff;
                border-radius:0 0 12px 12px;overflow:hidden;
                box-shadow:0 4px 16px rgba(0,0,0,.08);">
    <thead>
      <tr style="background:#1e3a5f;">
        <th style="padding:12px 16px;text-align:left;color:#f0c040;
                   font-family:Georgia,serif;letter-spacing:.05em;">Student</th>
        <th style="padding:12px 16px;text-align:center;color:#f0c040;
                   font-family:Georgia,serif;letter-spacing:.05em;">Review File #</th>
      </tr>
    </thead>
    <tbody>{rows}
    </tbody>
  </table>
</div>"""

# ── UI — Configuration ────────────────────────────────────────────────────────

st.markdown('<div class="section-label">Configuration</div>', unsafe_allow_html=True)

# Auto-detect course subfolders that contain a submissions/ directory
_detected = []
if BASE_FOLDER.is_dir():
    _detected = sorted([
        d for d in BASE_FOLDER.iterdir()
        if d.is_dir() and (d / "submissions").is_dir()
    ])

if _detected:
    _options = {d.name: str(d / "submissions") for d in _detected}
    col_sect, col_course, col_seed = st.columns([2, 2, 1])
    with col_sect:
        selected_section = st.selectbox(
            "Course section",
            options=list(_options.keys()),
            help=f"Subfolders of {BASE_FOLDER} that contain a submissions/ directory.",
        )
    submissions_dir = _options[selected_section]
else:
    # Fallback: manual path entry
    col_course, col_seed = st.columns([3, 1])
    submissions_dir = st.text_input(
        "Submissions folder",
        placeholder="/home/drkeithcox/Nextcloud/Teaching/Syllabi/Summer 26/30202/submissions",
    )

with col_course:
    course_id = st.text_input("Canvas course ID", placeholder="2500391")

with col_seed:
    seed_raw = st.text_input("Seed", placeholder="42", help="Optional random seed for reproducibility.")

seed = int(seed_raw) if seed_raw.strip().isdigit() else None

col_dry, _ = st.columns([2, 2])
with col_dry:
    dry_run = st.checkbox("Dry run — preview only, do not rename files", value=True)

st.markdown('<div style="margin-top:1.2rem;"></div>', unsafe_allow_html=True)
run = st.button("Run", type="primary")

# ── Execution ─────────────────────────────────────────────────────────────────

if run:
    errors = []
    if not submissions_dir:
        errors.append("Submissions folder path is required.")
    if not course_id.strip():
        errors.append("Canvas course ID is required.")
    if not CANVAS_TOKEN:
        errors.append("Canvas token not found — check ~/canvas-secrets.key.")
    if errors:
        for e in errors:
            st.error(e)
        st.stop()

    sub_path = Path(submissions_dir).expanduser().resolve()
    if not sub_path.is_dir():
        st.error(f"Directory not found: `{sub_path}`")
        st.stop()

    # Collect matching files
    files = sorted(
        [f for f in sub_path.iterdir() if FILENAME_RE.match(f.name)],
        key=lambda f: f.name.lower(),
    )
    if not files:
        st.error(
            "No matching submission files found. "
            "Expected Canvas bulk-download format: `login_canvasid_attachmentid_title.pdf`"
        )
        st.stop()

    # Fetch names from Canvas
    with st.spinner(f"Fetching student roster for course {course_id}…"):
        try:
            name_lookup = fetch_student_names(course_id.strip())
        except RuntimeError as e:
            st.error(str(e))
            st.stop()

    st.success(f"Found **{len(files)}** submission(s) · **{len(name_lookup)}** student(s) in roster")

    # Build records
    records = []
    for i, filepath in enumerate(files, start=1):
        m         = FILENAME_RE.match(filepath.name)
        canvas_id = m.group("canvas_id")
        ext       = m.group("ext").lower()
        title     = m.group("title")
        first, last = name_lookup.get(canvas_id, ("", f"[ID {canvas_id}]"))
        records.append({
            "number":        i,
            "canvas_id":     canvas_id,
            "first_name":    first,
            "last_name":     last,
            "original_file": filepath.name,
            "new_filename":  f"{i}{ext}",
            "ext":           ext,
            "title":         title,
            "filepath":      filepath,
        })

    # Assign peer reviews
    numbers  = [r["number"] for r in records]
    assigned = make_derangement(numbers, seed=seed)
    num_map  = {r["number"]: r for r in records}
    for rec, review_num in zip(records, assigned):
        rec["review_number"] = review_num

    # Rename + write outputs (real run only)
    if not dry_run:
        rename_errors = []
        for rec in records:
            try:
                rec["filepath"].rename(sub_path / rec["new_filename"])
            except Exception as e:
                rename_errors.append(f"{rec['original_file']}: {e}")
        if rename_errors:
            st.warning("Some files could not be renamed:\n" + "\n".join(rename_errors))
        else:
            st.success(f"✓ {len(records)} files renamed in `{sub_path}`")

        (sub_path / "submission_catalogue.csv").write_text(build_csv(records), encoding="utf-8")
        (sub_path / "peer_review_canvas.html").write_text(build_canvas_html(records), encoding="utf-8")
        st.success("✓ submission_catalogue.csv and peer_review_canvas.html written to submissions folder")
    else:
        st.info("Dry run — no files renamed or written. Uncheck 'Dry run' to apply changes.")

    # Assignment table
    st.markdown('<div class="section-label">Peer Review Assignments</div>', unsafe_allow_html=True)

    rows_html = ""
    for i, rec in enumerate(records):
        reviewer  = num_map[rec["review_number"]]
        stripe    = "background:#f8fafc;" if i % 2 else ""
        warn      = " ⚠️" if rec["last_name"].startswith("[ID") else ""
        rows_html += f"""
        <tr style="{stripe}">
          <td><span class="badge">{rec['number']}</span></td>
          <td>{rec['last_name']}, {rec['first_name']}{warn}</td>
          <td style="color:#64748b;font-size:.85em;">{rec['new_filename']}</td>
          <td style="text-align:center;"><span class="badge">{rec['review_number']}</span></td>
          <td>{reviewer['last_name']}, {reviewer['first_name']}</td>
        </tr>"""

    st.markdown(f"""
    <table class="assign-table">
      <thead>
        <tr>
          <th>#</th><th>Student</th><th>File</th><th>Reviews #</th><th>Reviewer</th>
        </tr>
      </thead>
      <tbody>{rows_html}</tbody>
    </table>
    """, unsafe_allow_html=True)

    # Downloads
    st.markdown('<div class="section-label">Downloads</div>', unsafe_allow_html=True)
    dl1, dl2 = st.columns(2)
    with dl1:
        st.download_button(
            label="⬇ submission_catalogue.csv",
            data=build_csv(records),
            file_name="submission_catalogue.csv",
            mime="text/csv",
        )
    with dl2:
        st.download_button(
            label="⬇ peer_review_canvas.html",
            data=build_canvas_html(records),
            file_name="peer_review_canvas.html",
            mime="text/html",
        )

    if dry_run:
        st.caption(
            "Download buttons above are available in dry-run mode. "
            "Uncheck 'Dry run' to also rename files and write outputs to disk."
        )