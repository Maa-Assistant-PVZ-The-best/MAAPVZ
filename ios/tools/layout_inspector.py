"""Universal iOS Layout Inspector: CLI & lightweight Flask Web UI."""
from __future__ import annotations

import argparse
import base64
import gc
import io
import json
import sys
import threading
import time
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import numpy as np
from PIL import Image, ImageDraw, ImageFont

HERE = Path(__file__).resolve().parent
IOS_DIR = HERE.parent
ROOT = IOS_DIR.parent
for p in (str(ROOT), str(IOS_DIR), str(ROOT / "agent")):
    if p not in sys.path:
        sys.path.insert(0, p)

from ios.geometry import (
    AnchorStrategy,
    BoardGrid,
    CoordSpace,
    CoordinateProvider,
    LayoutProvider,
    LayoutSnapshot,
    Point,
    Rect,
    Size,
    TransformContext,
    detect_content_rect,
    inverse_transform,
    validate_landscape,
)
from ios.scenes import SceneResolver


def _load_bgr_image(path: Path) -> np.ndarray:
    with Image.open(path) as im:
        rgb = np.asarray(im.convert("RGB"))
    return np.ascontiguousarray(rgb[:, :, ::-1])


def _normalize_to_720(bgr: np.ndarray) -> np.ndarray:
    h, w = bgr.shape[:2]
    if h == 720:
        return bgr
    target_w = int(round(w * 720.0 / h))
    rgb = Image.fromarray(bgr[:, :, ::-1])
    resized = rgb.resize((target_w, 720), Image.Resampling.BILINEAR)
    return np.ascontiguousarray(np.asarray(resized)[:, :, ::-1])


def render_annotated_image(
    bgr_frame: np.ndarray,
    snapshot: LayoutSnapshot,
    *,
    trajectories: Optional[List[Tuple[str, Tuple[int, int], Optional[Tuple[int, int]], bool]]] = None,
    show_grid: bool = True,
    show_slots: bool = True,
    show_tools: bool = True,
    show_rois: bool = True,
) -> Image.Image:
    """Draw calibrated semantic points, 9x5 grid, ROIs, and dry-run trajectories."""
    img = Image.fromarray(bgr_frame[:, :, 2::-1]).convert("RGBA")
    overlay = Image.new("RGBA", img.size, (0, 0, 0, 0))
    draw = ImageDraw.Draw(overlay)
    font = ImageFont.load_default()

    if show_rois:
        for rname, rect in snapshot.rois_frame.items():
            x, y, w, h = rect.as_int_tuple()
            draw.rectangle([x, y, x + w, y + h], outline=(0, 210, 255, 220), width=2)
            draw.text((x + 2, max(0, y - 12)), rname, fill=(0, 230, 255, 255), font=font)

    if show_grid and snapshot.grid_frame is not None:
        for c in range(1, 10):
            for r in range(1, 6):
                pt = snapshot.grid_frame.cell_center(c, r)
                x, y = pt.as_int_tuple()
                draw.ellipse([x - 5, y - 5, x + 5, y + 5], fill=(255, 215, 0, 180), outline=(0, 0, 0, 220))
                draw.line([x - 8, y, x + 8, y], fill=(255, 215, 0, 220), width=1)
                draw.line([x, y - 8, x, y + 8], fill=(255, 215, 0, 220), width=1)
                draw.text((x + 6, y - 10), f"{c}_{r}", fill=(255, 255, 255, 255), font=font)

    for key, pt in snapshot.coords_frame.items():
        if key.startswith("种植物_初始化_格子"):
            continue
        is_slot = "槽位" in key or "切换形态" in key
        if is_slot and not show_slots:
            continue
        if not is_slot and not show_tools:
            continue
        if key.startswith("slot_") or key in ("shovel", "energy_bean", "artifact", "pause", "speed", "next_wave"):
            # Skip duplicate alias if canonical CN key is also present
            continue
        x, y = pt.as_int_tuple()
        color = (80, 255, 120, 230) if is_slot else (255, 90, 180, 230)
        draw.ellipse([x - 6, y - 6, x + 6, y + 6], fill=color, outline=(0, 0, 0, 255))
        draw.text((x + 8, y - 6), key, fill=color, font=font)

    if trajectories:
        for idx, (label, p1, p2, noint) in enumerate(trajectories, 1):
            c = (255, 80, 80, 240) if noint else (80, 180, 255, 240)
            if p2 is not None:
                draw.line([p1[0], p1[1], p2[0], p2[1]], fill=c, width=3)
                draw.ellipse([p1[0] - 4, p1[1] - 4, p1[0] + 4, p1[1] + 4], fill=(255, 255, 0, 255))
                draw.ellipse([p2[0] - 5, p2[1] - 5, p2[0] + 5, p2[1] + 5], fill=c)
                mx, my = (p1[0] + p2[0]) // 2, (p1[1] + p2[1]) // 2
                draw.text((mx + 4, my - 10), f"{idx}:{label}", fill=c, font=font)
            else:
                draw.ellipse([p1[0] - 7, p1[1] - 7, p1[0] + 7, p1[1] + 7], outline=c, width=3)
                draw.text((p1[0] + 8, p1[1] + 4), f"{idx}:{label}", fill=c, font=font)

    return Image.alpha_composite(img, overlay).convert("RGB")


def _dry_run_jobset(
    jobset_path: Path,
    snapshot: LayoutSnapshot,
    table_idx: int = 0,
    chain_kind: str = "end",
    is_boss: bool = False,
) -> Dict[str, Any]:
    from actions.batch_swipe import BatchSwipe
    from jobset.compile import build_chain_nodes
    from jobset.engine import JobSet

    raw = json.loads(jobset_path.read_text(encoding="utf-8"))
    js = JobSet(raw, code=str(raw.get("code") or jobset_path.stem))
    if not (0 <= table_idx < len(js.tables)):
        raise ValueError(f"table index {table_idx} out of range (0..{len(js.tables)-1})")
    table = js.tables[table_idx]
    coords = CoordinateProvider.resolve_coords(snapshot)

    # Prefer compiled DSL if present, otherwise compile from rules
    compiled = (table.raw.get("compiled") or {}).get("boss" if is_boss else "normal") or {}
    node_map = {
        "once": "无尽挑战_进入到局内_boss" if is_boss else "无尽挑战_进入到局内",
        "loop": "无尽挑战_组合动作_循环_boss" if is_boss else "无尽挑战_组合动作_循环",
        "end": "无尽挑战_组合动作_收尾_boss" if is_boss else "无尽挑战_组合动作_收尾",
    }
    dsl_str = (compiled.get(node_map[chain_kind]) or {}).get("custom_action_param")
    if not isinstance(dsl_str, str) or not dsl_str.strip():
        nodes = build_chain_nodes(table.rules(is_boss), coords, 80, raw.get("actionInterval"))
        dsl_str = (nodes.get(chain_kind) or {}).get("dsl") or ""

    bs = BatchSwipe()
    bs.COORDS = {k: tuple(v) for k, v in coords.items()}
    # Strip leading @interval; before parsing
    clean_dsl = dsl_str.strip()
    interval = bs.INTERVAL
    if clean_dsl.startswith("@"):
        seg, _, rest = clean_dsl.partition(";")
        try:
            interval = float(seg.lstrip("@").strip() or interval)
        except ValueError:
            pass
        clean_dsl = rest.strip()

    actions = bs._parse_actions(clean_dsl) or []
    exec_actions = [
        a for a in actions
        if isinstance(a, dict) and str(a.get("type", "")).lower() in bs.EXEC_TYPES
    ]
    missing = bs._missing_coords(exec_actions)

    resolved_steps = []
    trajectories: List[Tuple[str, Tuple[int, int], Optional[Tuple[int, int]], bool]] = []
    for i, act in enumerate(exec_actions):
        t = str(act.get("type", "")).lower()
        noint = act.get("_noint") is not None
        nxt = exec_actions[i + 1] if i + 1 < len(exec_actions) else None
        mid_group = noint and isinstance(nxt, dict) and nxt.get("_noint") == act.get("_noint")
        gap_ms = 0.0 if mid_group else (interval * 1000.0)
        if t == "swipe":
            p1 = tuple(coords[act["from"]][:2]) if act.get("from") in coords else None
            p2 = tuple(coords[act["to"]][:2]) if act.get("to") in coords else None
            resolved_steps.append({
                "index": i + 1,
                "type": "swipe",
                "from_key": act.get("from"),
                "to_key": act.get("to"),
                "from": p1,
                "to": p2,
                "duration_ms": act.get("duration", 100),
                "noint": noint,
                "app_gap_after_ms": gap_ms,
            })
            if p1 and p2:
                trajectories.append((f"swipe", p1, p2, noint))
        elif t == "click":
            p1 = tuple(coords[act["target"]][:2]) if act.get("target") in coords else None
            resolved_steps.append({
                "index": i + 1,
                "type": "click",
                "target_key": act.get("target"),
                "target": p1,
                "noint": noint,
                "app_gap_after_ms": gap_ms,
            })
            if p1:
                trajectories.append(("click", p1, None, noint))
        elif t == "sleep":
            resolved_steps.append({
                "index": i + 1,
                "type": "sleep",
                "seconds": act.get("seconds", 0.2),
                "noint": noint,
                "app_gap_after_ms": gap_ms,
            })
        elif t == "multi":
            fingers = []
            for f in act.get("fingers") or []:
                p1 = tuple(coords[f["from"]][:2]) if f.get("from") in coords else None
                p2 = tuple(coords[f["to"]][:2]) if f.get("to") in coords else None
                fingers.append({"from": p1, "to": p2, "duration": f.get("duration", 100)})
                if p1 and p2:
                    trajectories.append(("multi", p1, p2, noint))
            resolved_steps.append({
                "index": i + 1,
                "type": "multi",
                "fingers": fingers,
                "noint": noint,
                "app_gap_after_ms": gap_ms,
            })

    return {
        "jobset_code": js.code,
        "table_index": table_idx,
        "chain": chain_kind,
        "is_boss": is_boss,
        "dsl": dsl_str,
        "missing_coords": missing,
        "step_count": len(resolved_steps),
        "steps": resolved_steps,
        "trajectories": trajectories,
    }


# ---------------------------------------------------------------------------
# CLI commands
# ---------------------------------------------------------------------------

def cmd_shot(args) -> int:
    import ios.device as device

    def wait(job, seconds=15):
        t0 = time.monotonic()
        while not job.done:
            if time.monotonic() - t0 > seconds:
                raise TimeoutError("timeout")
            time.sleep(0.02)
        if not job.succeeded:
            raise RuntimeError("job failed")
        return job

    found = device.devices()
    udid = args.udid or (found[0] if len(found) == 1 else None)
    if udid not in found:
        raise RuntimeError(f"未找到唯一 USB 设备: {found}")
    cfg = json.loads((IOS_DIR / "config.json").read_text(encoding="utf-8"))
    out_dir = Path(args.out)
    out_dir.mkdir(parents=True, exist_ok=True)
    ctrl = device.connect(udid, cfg["controller"], raw=False, wait=wait)
    frame, elapsed_ms = device.capture_once(ctrl, wait)
    fh, fw = frame.shape[:2]
    from ios.controller import classify_frame
    if classify_frame(frame) != "normal" or fh != 720:
        raise RuntimeError("请横屏进入稳定游戏画面，未保存截图")
    out_path = out_dir / "inspector_frame.png"
    if out_path.exists():
        out_path = out_dir / f"inspector_frame-{time.time_ns()}.png"
    Image.fromarray(frame[:, :, 2::-1]).save(out_path)
    provider = LayoutProvider()
    profile = provider.select_profile(Size(fw, fh)) if fw >= fh else None
    print(json.dumps({
        "raw_resolution": list(ctrl.resolution),
        "frame_size": [fw, fh],
        "elapsed_ms": round(elapsed_ms, 2),
        "profile": profile.name if profile else "portrait-unsupported",
        "saved": str(out_path),
    }, ensure_ascii=False, indent=2))
    return 0


def cmd_measure(args) -> int:
    """Record only explicitly reviewed geometry, never edit a scene or user profile."""
    import hashlib
    from ios.calibration import STORE, digest, measured, validate
    from ios.controller import classify_frame
    from ios.tools.audit_ios_nodes import load_android_nodes, run_audit
    image = Path(args.image)
    bgr = _load_bgr_image(image)
    h, w = bgr.shape[:2]
    if classify_frame(bgr) != "normal" or h != 720:
        raise ValueError("必须使用 XDB 横屏 720 短边原帧")
    size = Size(w, h)
    nodes, errors = load_android_nodes()
    pending = {r["name"] for r in run_audit(write_files=False)[0]
               if r["category"].startswith("F:") or r["ios_override"] in
               {"ios/profiles/measurements", "ios/profiles/scene_mapping.json"}}
    if errors or args.node not in pending or args.node in measured(nodes, size):
        raise ValueError("不是可测量节点或已存在同尺寸记录")
    body = nodes[args.node]["body"]
    fields = json.loads(args.fields)
    validate(body, fields, size)
    cr = detect_content_rect(bgr)
    record = dict(node=args.node, source=digest(body), image=hashlib.sha256(image.read_bytes()).hexdigest(),
                  frame=[w, h], content=list(cr.as_int_tuple()), fields=fields)
    print("[iOS:测量] " + json.dumps(record, ensure_ascii=False), file=sys.stderr)
    if args.apply:
        STORE.mkdir(exist_ok=True)
        path = STORE / f"{w}x{h}-{digest(record)}.json"
        with path.open("x", encoding="utf-8") as stream:
            json.dump(record, stream, ensure_ascii=False, indent=2)
        print(f"[iOS:测量] 已写入 {path}", file=sys.stderr)
    return 0


def cmd_check(args) -> int:
    bgr = _normalize_to_720(_load_bgr_image(Path(args.image)))
    fh, fw = bgr.shape[:2]
    frame_size = Size(fw, fh)
    validate_landscape(frame_size)
    cr = detect_content_rect(bgr)
    provider = LayoutProvider()
    resolver = SceneResolver(provider, world=args.world)
    if args.scene and args.scene != "auto":
        state, snap = resolver.resolve(bgr, forced_scene=args.scene)
    else:
        state, snap = resolver.resolve(bgr)
    print(json.dumps({
        "frame_size": [fw, fh],
        "content_rect": cr.as_int_tuple(),
        "profile": snap.profile_name if snap else provider.select_profile(frame_size, cr).name,
        "scene": state.base_scene,
        "overlays": list(state.overlays),
        "confidence": state.confidence,
        "scores": state.scores,
        "elapsed_ms": round(state.elapsed_ms, 2),
        "status": snap.status.value if snap else "unverified",
        "coord_count": len(snap.coords_frame) if snap else 0,
        "roi_count": len(snap.rois_frame) if snap else 0,
    }, ensure_ascii=False, indent=2))
    return 0


def cmd_export_coords(args) -> int:
    provider = LayoutProvider()
    frame_size = Size(args.width, args.height)
    snap = provider.resolve(frame_size, args.scene, world=args.world, profile_override=args.profile)
    payload = CoordinateProvider.build_runtime_payload(snap)
    if args.out:
        Path(args.out).write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    else:
        print(json.dumps(payload, ensure_ascii=False, indent=2))
    return 0


def cmd_render(args) -> int:
    bgr = _normalize_to_720(_load_bgr_image(Path(args.image)))
    fh, fw = bgr.shape[:2]
    provider = LayoutProvider()
    snap = provider.resolve(Size(fw, fh), args.scene, world=args.world)
    annotated = render_annotated_image(bgr, snap)
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    annotated.save(out)
    print(f"Saved annotated screenshot to {out} ({len(snap.coords_frame)} coords, {len(snap.rois_frame)} rois)")
    return 0


def cmd_dry_run(args) -> int:
    bgr = _normalize_to_720(_load_bgr_image(Path(args.image)))
    fh, fw = bgr.shape[:2]
    provider = LayoutProvider()
    snap = provider.resolve(Size(fw, fh), "battle", world=args.world)
    report = _dry_run_jobset(
        Path(args.jobset),
        snap,
        table_idx=args.table,
        chain_kind=args.chain,
        is_boss=args.boss,
    )
    if args.out:
        annotated = render_annotated_image(bgr, snap, trajectories=report["trajectories"])
        out = Path(args.out)
        out.parent.mkdir(parents=True, exist_ok=True)
        annotated.save(out)
    printable = {k: v for k, v in report.items() if k != "trajectories"}
    print(json.dumps(printable, ensure_ascii=False, indent=2))
    return 0 if not report["missing_coords"] else 2


# ---------------------------------------------------------------------------
# Lightweight Flask Web UI
# ---------------------------------------------------------------------------

_HTML_TEMPLATE = """<!doctype html>
<html lang="zh-CN">
<head>
<meta charset="utf-8" />
<title>MAAPVZ iOS Layout Inspector</title>
<style>
  body { font-family: system-ui, sans-serif; margin: 0; background: #16181d; color: #e6e9ef; display: flex; height: 100vh; }
  #left { flex: 1; display: flex; flex-direction: column; padding: 10px; overflow: auto; }
  #toolbar { display: flex; flex-wrap: wrap; gap: 8px; align-items: center; margin-bottom: 8px; background: #20242c; padding: 8px; border-radius: 6px; }
  #canvasWrap { position: relative; overflow: auto; background: #0d0f12; border: 1px solid #303642; border-radius: 6px; flex: 1; }
  canvas { display: block; cursor: crosshair; }
  #right { width: 380px; background: #20242c; border-left: 1px solid #303642; padding: 12px; overflow-y: auto; font-size: 13px; }
  button, select, input { background: #2b313c; color: #e6e9ef; border: 1px solid #444c5c; border-radius: 4px; padding: 4px 8px; font-size: 12px; }
  button:hover { background: #384050; cursor: pointer; }
  .section { margin-bottom: 12px; padding-bottom: 10px; border-bottom: 1px solid #303642; }
  pre { background: #13151a; padding: 8px; border-radius: 4px; max-height: 220px; overflow: auto; font-size: 11px; }
</style>
</head>
<body>
<div id="left">
  <div id="toolbar">
    <button onclick="refreshState()">刷新帧/状态</button>
    <label>场景:
      <select id="sceneSel" onchange="refreshState()">
        <option value="battle">battle</option>
        <option value="selection">selection</option>
        <option value="artifact_popup">artifact_popup</option>
        <option value="pause">pause</option>
        <option value="settlement">settlement</option>
      </select>
    </label>
    <label>模式:
      <select id="modeSel">
        <option value="inspect">查看 / 坐标追踪</option>
        <option value="point">点击标注语义点</option>
        <option value="roi">拖拽标注 ROI</option>
        <option value="node_roi">拖拽标注节点 ROI</option>
        <option value="grid4">4点生成9x5网格</option>
        <option value="live_tap">实机单点测试(需确认)</option>
      </select>
    </label>
    <label>策略:
      <select id="stratSel">
        <option value="center">center</option>
        <option value="left">left</option>
        <option value="right">right</option>
        <option value="top">top</option>
        <option value="bottom">bottom</option>
        <option value="relative">relative</option>
      </select>
    </label>
    <input id="keyInput" placeholder="语义键名 / ROI名" size="22" />
    <button onclick="exportJson()">导出配置 JSON</button>
  </div>
  <div id="canvasWrap"><canvas id="cv"></canvas></div>
</div>
<div id="right">
  <div class="section">
    <strong>设备与布局状态</strong>
    <pre id="metaBox">加载中...</pre>
  </div>
  <div class="section">
    <strong>最后点击 / 转换追踪</strong>
    <pre id="traceBox">点击画布查看 FrameSpace / ReferenceSpace 坐标</pre>
  </div>
  <div class="section">
    <strong>节点级校准模式 (Phase 4)</strong>
    <div style="margin:6px 0;display:flex;gap:4px;flex-wrap:wrap">
      <select id="nodeTaskSel" onchange="loadNodeList()" style="max-width:170px"><option value="">全部任务</option></select>
      <select id="nodeFilterSel" onchange="loadNodeList()">
        <option value="all">全部节点</option>
        <option value="unadapted">仅未适配(待校准)</option>
        <option value="unverified">缺少实机验证</option>
      </select>
    </div>
    <div style="margin:6px 0;display:flex;gap:4px">
      <input id="nodeSearch" placeholder="搜索节点名..." oninput="loadNodeList()" style="flex:1" />
    </div>
    <select id="nodeSel" onchange="selectNode()" size="5" style="width:100%;margin-bottom:6px"></select>
    <div style="display:flex;gap:6px;margin-bottom:6px">
      <button onclick="testSelectedNode()">测试识别 (OCR/模板)</button>
      <button onclick="saveSelectedNode()">保存 iOS 覆盖</button>
    </div>
    <pre id="nodeDetailBox">选择节点查看原版与 iOS 映射详情</pre>
  </div>
  <div class="section">
    <strong>已解析语义坐标 (<span id="coordCount">0</span>)</strong>
    <pre id="coordsBox"></pre>
  </div>
</div>
<script>
let STATE = null;
let dragStart = null;
let gridClicks = [];
let NODE_LIST = [];
let LAST_DRAG_ROI = null;
const cv = document.getElementById('cv');
const ctx = cv.getContext('2d');
const img = new Image();

async function refreshState() {
  const scene = document.getElementById('sceneSel').value;
  const res = await fetch(`/api/state?scene=${encodeURIComponent(scene)}`);
  STATE = await res.json();
  document.getElementById('metaBox').textContent = JSON.stringify({
    frame_size: STATE.frame_size,
    raw_size: STATE.raw_size,
    profile: STATE.profile,
    status: STATE.status,
    scene: STATE.scene,
    detected: STATE.detected,
  }, null, 2);
  document.getElementById('coordCount').textContent = Object.keys(STATE.coords).length;
  document.getElementById('coordsBox').textContent = JSON.stringify(STATE.coords, null, 2);
  img.onload = drawOverlay;
  img.src = 'data:image/png;base64,' + STATE.image_b64;
}

async function initNodeMode() {
  const res = await fetch('/api/nodes/tasks');
  const data = await res.json();
  const sel = document.getElementById('nodeTaskSel');
  for (const t of (data.tasks || [])) {
    const opt = document.createElement('option');
    opt.value = t; opt.textContent = t;
    sel.appendChild(opt);
  }
  await loadNodeList();
}

async function loadNodeList() {
  const task = document.getElementById('nodeTaskSel').value;
  const flt = document.getElementById('nodeFilterSel').value;
  const q = document.getElementById('nodeSearch').value;
  const params = new URLSearchParams();
  if (task) params.set('task', task);
  if (flt === 'unadapted') params.set('unadapted', '1');
  if (flt === 'unverified') params.set('unverified', '1');
  if (q) params.set('search', q);
  const res = await fetch('/api/nodes?' + params.toString());
  const data = await res.json();
  NODE_LIST = data.nodes || [];
  const sel = document.getElementById('nodeSel');
  sel.innerHTML = '';
  for (const n of NODE_LIST.slice(0, 200)) {
    const opt = document.createElement('option');
    opt.value = n.name;
    opt.textContent = `[${n.status}] ${n.name}`;
    sel.appendChild(opt);
  }
}

async function selectNode() {
  const name = document.getElementById('nodeSel').value;
  if (!name) return;
  const res = await fetch('/api/nodes/' + encodeURIComponent(name));
  const data = await res.json();
  document.getElementById('nodeDetailBox').textContent = JSON.stringify(data, null, 2);
}

async function testSelectedNode() {
  const name = document.getElementById('nodeSel').value;
  if (!name) return;
  const body = LAST_DRAG_ROI ? { roi: LAST_DRAG_ROI } : {};
  const res = await fetch('/api/nodes/' + encodeURIComponent(name) + '/test', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(body),
  });
  const data = await res.json();
  document.getElementById('nodeDetailBox').textContent = JSON.stringify(data, null, 2);
}

async function saveSelectedNode() {
  const name = document.getElementById('nodeSel').value;
  if (!name || !LAST_DRAG_ROI) {
    alert('请先在画布上以「拖拽标注节点 ROI」模式框选区域');
    return;
  }
  const strat = document.getElementById('stratSel').value;
  const res = await fetch('/api/nodes/' + encodeURIComponent(name) + '/save', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ roi: LAST_DRAG_ROI, strategy: strat, status: 'verified-offline' }),
  });
  const data = await res.json();
  document.getElementById('nodeDetailBox').textContent = JSON.stringify(data, null, 2);
  await loadNodeList();
}

function drawOverlay() {
  cv.width = img.width;
  cv.height = img.height;
  ctx.drawImage(img, 0, 0);
  if (!STATE) return;
  ctx.font = '11px monospace';
  for (const [k, r] of Object.entries(STATE.rois || {})) {
    ctx.strokeStyle = '#00d2ff';
    ctx.lineWidth = 2;
    ctx.strokeRect(r[0], r[1], r[2], r[3]);
    ctx.fillStyle = '#00d2ff';
    ctx.fillText(k, r[0] + 2, Math.max(12, r[1] - 3));
  }
  for (const [k, p] of Object.entries(STATE.coords || {})) {
    const isGrid = k.includes('格子');
    ctx.fillStyle = isGrid ? '#ffd700' : '#50ff78';
    ctx.beginPath();
    ctx.arc(p[0], p[1], isGrid ? 4 : 5, 0, Math.PI * 2);
    ctx.fill();
    if (!isGrid || k.endsWith('1_1') || k.endsWith('9_5')) {
      ctx.fillText(k.replace('种植物_初始化_', ''), p[0] + 6, p[1] - 4);
    }
  }
}

cv.addEventListener('mousedown', (e) => {
  const rect = cv.getBoundingClientRect();
  dragStart = { x: Math.round(e.clientX - rect.left), y: Math.round(e.clientY - rect.top) };
});

cv.addEventListener('mouseup', async (e) => {
  if (!dragStart || !STATE) return;
  const rect = cv.getBoundingClientRect();
  const x2 = Math.round(e.clientX - rect.left);
  const y2 = Math.round(e.clientY - rect.top);
  const mode = document.getElementById('modeSel').value;
  const strat = document.getElementById('stratSel').value;
  const key = document.getElementById('keyInput').value.trim();

  const tr = await (await fetch('/api/trace', {
    method: 'POST', headers: {'Content-Type': 'application/json'},
    body: JSON.stringify({ x: x2, y: y2, strategy: strat, scene: STATE.scene })
  })).json();
  document.getElementById('traceBox').textContent = JSON.stringify(tr, null, 2);

  if (mode === 'point' && key) {
    await fetch('/api/update_point', {
      method: 'POST', headers: {'Content-Type': 'application/json'},
      body: JSON.stringify({ scene: STATE.scene, key, x: x2, y: y2, strategy: strat })
    });
    await refreshState();
  } else if (mode === 'roi' && key) {
    const rx = Math.min(dragStart.x, x2), ry = Math.min(dragStart.y, y2);
    const rw = Math.abs(x2 - dragStart.x), rh = Math.abs(y2 - dragStart.y);
    if (rw > 4 && rh > 4) {
      await fetch('/api/update_roi', {
        method: 'POST', headers: {'Content-Type': 'application/json'},
        body: JSON.stringify({ scene: STATE.scene, key, rect: [rx, ry, rw, rh], strategy: strat })
      });
      await refreshState();
    }
  } else if (mode === 'node_roi') {
    const rx = Math.min(dragStart.x, x2), ry = Math.min(dragStart.y, y2);
    const rw = Math.abs(x2 - dragStart.x), rh = Math.abs(y2 - dragStart.y);
    if (rw > 4 && rh > 4) {
      LAST_DRAG_ROI = [rx, ry, rw, rh];
      document.getElementById('traceBox').textContent = '已框选节点 ROI (FrameSpace): ' + JSON.stringify(LAST_DRAG_ROI);
    }
  } else if (mode === 'grid4') {
    gridClicks.push([x2, y2]);
    if (gridClicks.length === 4) {
      await fetch('/api/update_grid', {
        method: 'POST', headers: {'Content-Type': 'application/json'},
        body: JSON.stringify({ scene: STATE.scene, corners: gridClicks })
      });
      gridClicks = [];
      await refreshState();
    }
  } else if (mode === 'live_tap') {
    if (confirm(`确认向真机发送单点测试 (${x2}, ${y2})？`)) {
      const r = await (await fetch('/api/live_tap', {
        method: 'POST', headers: {'Content-Type': 'application/json'},
        body: JSON.stringify({ x: x2, y: y2, confirmed: true })
      })).json();
      alert(JSON.stringify(r));
    }
  }
  dragStart = null;
});

function exportJson() {
  window.open('/api/export?scene=' + encodeURIComponent(document.getElementById('sceneSel').value));
}

refreshState();
initNodeMode();
</script>
</body>
</html>"""


def create_inspector_app(image_path: Optional[str] = None, udid: Optional[str] = None):
    from flask import Flask, jsonify, request

    app = Flask(__name__)
    provider = LayoutProvider()
    state_holder: Dict[str, Any] = {
        "bgr": _normalize_to_720(_load_bgr_image(Path(image_path))) if image_path else None,
        "raw_size": None,
        "udid": udid,
        "native_ctrl": None,
        "native_udid": None,
        "ctrl_lock": threading.Lock(),
    }

    def _wait_job(job, seconds=15):
        t0 = time.monotonic()
        while not job.done:
            if time.monotonic() - t0 > seconds:
                raise TimeoutError("timeout")
            time.sleep(0.02)
        if not job.succeeded:
            raise RuntimeError("job failed")
        return job

    def _get_or_connect_ctrl():
        import ios.device as device

        found = device.devices()
        target_udid = state_holder["udid"] or (found[0] if len(found) == 1 else None)
        if target_udid not in found:
            raise RuntimeError(f"未找到唯一 USB 设备: {found}")
        if state_holder["native_ctrl"] is not None and state_holder["native_udid"] == target_udid:
            if getattr(state_holder["native_ctrl"], "connected", False):
                return state_holder["native_ctrl"]
        if state_holder["native_ctrl"] is not None:
            state_holder["native_ctrl"] = None
            gc.collect()
        cfg = json.loads((IOS_DIR / "config.json").read_text(encoding="utf-8"))
        ctrl = device.connect(target_udid, cfg["controller"], raw=False, wait=_wait_job)
        state_holder["native_ctrl"] = ctrl
        state_holder["native_udid"] = target_udid
        return ctrl
    if state_holder["bgr"] is None:
        sample = IOS_DIR / "runs" / "20261210-143258-862214" / "before.png"
        if sample.is_file():
            state_holder["bgr"] = _normalize_to_720(_load_bgr_image(sample))
        else:
            state_holder["bgr"] = np.zeros((720, 1558, 3), dtype=np.uint8)

    def _scene_file(profile_name: str, scene: str) -> Path:
        p = provider.profiles_dir / profile_name / "scenes" / f"{scene}.json"
        p.parent.mkdir(parents=True, exist_ok=True)
        return p

    def _load_scene_doc(profile_name: str, scene: str, ref_size: Size) -> Dict[str, Any]:
        p = _scene_file(profile_name, scene)
        if p.is_file():
            return json.loads(p.read_text(encoding="utf-8"))
        return {
            "scene": scene,
            "profile": profile_name,
            "reference_size": ref_size.to_list(),
            "status": "unverified",
            "points": {},
            "rois": {},
            "anchors": [],
        }

    def _save_scene_doc(profile_name: str, scene: str, doc: Dict[str, Any]) -> None:
        p = _scene_file(profile_name, scene)
        p.write_text(json.dumps(doc, ensure_ascii=False, indent=2), encoding="utf-8")
        provider._scene_cache.pop((profile_name, scene), None)
        provider.invalidate()

    @app.get("/")
    def index():
        return _HTML_TEMPLATE

    @app.get("/api/state")
    def api_state():
        scene = request.args.get("scene", "battle")
        bgr = state_holder["bgr"]
        fh, fw = bgr.shape[:2]
        snap = provider.resolve(Size(fw, fh), scene, force=True)
        buf = io.BytesIO()
        Image.fromarray(bgr[:, :, 2::-1]).save(buf, format="PNG")
        b64 = base64.b64encode(buf.getvalue()).decode("ascii")
        resolver = SceneResolver(provider)
        det_state, _ = resolver.resolve(bgr)
        return jsonify({
            "frame_size": [fw, fh],
            "raw_size": state_holder["raw_size"],
            "profile": snap.profile_name,
            "status": snap.status.value,
            "scene": scene,
            "detected": {"base": det_state.base_scene, "overlays": list(det_state.overlays), "conf": det_state.confidence},
            "coords": CoordinateProvider.resolve_coords(snap),
            "rois": CoordinateProvider.resolve_rois(snap),
            "image_b64": b64,
        })

    @app.post("/api/trace")
    def api_trace():
        body = request.get_json(force=True)
        bgr = state_holder["bgr"]
        fh, fw = bgr.shape[:2]
        snap = provider.resolve(Size(fw, fh), body.get("scene", "battle"))
        ctx = TransformContext(frame_size=Size(fw, fh), ref_size=snap.ref_size)
        strat = AnchorStrategy(body.get("strategy", "center"))
        pt_frame = Point(float(body["x"]), float(body["y"]), CoordSpace.FRAME)
        pt_ref = inverse_transform(pt_frame, CoordSpace.REFERENCE, ctx, strategy=strat)
        return jsonify({"frame": pt_frame.to_dict(), "reference": pt_ref.to_dict(), "strategy": strat.value})

    @app.post("/api/update_point")
    def api_update_point():
        body = request.get_json(force=True)
        scene = body.get("scene", "battle")
        key = str(body["key"]).strip()
        strat = AnchorStrategy(body.get("strategy", "center"))
        bgr = state_holder["bgr"]
        fh, fw = bgr.shape[:2]
        snap = provider.resolve(Size(fw, fh), scene)
        ctx = TransformContext(frame_size=Size(fw, fh), ref_size=snap.ref_size)
        pt_ref = inverse_transform(Point(float(body["x"]), float(body["y"]), CoordSpace.FRAME), CoordSpace.REFERENCE, ctx, strategy=strat)
        doc = _load_scene_doc(snap.profile_name, scene, snap.ref_size)
        doc.setdefault("points", {})[key] = {
            "ref_point": pt_ref.as_int_tuple(),
            "strategy": strat.value,
            "status": "verified-offline",
        }
        _save_scene_doc(snap.profile_name, scene, doc)
        return jsonify({"ok": True, "key": key, "ref_point": pt_ref.as_int_tuple()})

    @app.post("/api/update_roi")
    def api_update_roi():
        body = request.get_json(force=True)
        scene = body.get("scene", "battle")
        key = str(body["key"]).strip()
        strat = AnchorStrategy(body.get("strategy", "center"))
        rx, ry, rw, rh = [float(v) for v in body["rect"]]
        bgr = state_holder["bgr"]
        fh, fw = bgr.shape[:2]
        snap = provider.resolve(Size(fw, fh), scene)
        ctx = TransformContext(frame_size=Size(fw, fh), ref_size=snap.ref_size)
        r_ref = inverse_transform(Rect(rx, ry, rw, rh, CoordSpace.FRAME), CoordSpace.REFERENCE, ctx, strategy=strat)
        doc = _load_scene_doc(snap.profile_name, scene, snap.ref_size)
        doc.setdefault("rois", {})[key] = {
            "ref_rect": r_ref.as_int_tuple(),
            "strategy": strat.value,
            "status": "verified-offline",
        }
        _save_scene_doc(snap.profile_name, scene, doc)
        return jsonify({"ok": True, "key": key, "ref_rect": r_ref.as_int_tuple()})

    @app.post("/api/update_grid")
    def api_update_grid():
        body = request.get_json(force=True)
        scene = body.get("scene", "battle")
        bgr = state_holder["bgr"]
        fh, fw = bgr.shape[:2]
        snap = provider.resolve(Size(fw, fh), scene)
        ctx = TransformContext(frame_size=Size(fw, fh), ref_size=snap.ref_size)
        doc = _load_scene_doc(snap.profile_name, scene, snap.ref_size)
        grid_doc = doc.setdefault("grid", {"mode": "bilinear", "strategy": "center", "corners": {}, "cell_overrides": {}})
        if "corners" in body and len(body["corners"]) == 4:
            names = ("tl", "tr", "bl", "br")
            for name, pt in zip(names, body["corners"]):
                rp = inverse_transform(Point(float(pt[0]), float(pt[1]), CoordSpace.FRAME), CoordSpace.REFERENCE, ctx, strategy=AnchorStrategy.CENTER)
                grid_doc.setdefault("corners", {})[name] = list(rp.as_int_tuple())
        if "cell_override" in body:
            ov = body["cell_override"]
            rp = inverse_transform(Point(float(ov["x"]), float(ov["y"]), CoordSpace.FRAME), CoordSpace.REFERENCE, ctx, strategy=AnchorStrategy.CENTER)
            grid_doc.setdefault("cell_overrides", {})[f"{int(ov['col'])}_{int(ov['row'])}"] = list(rp.as_int_tuple())
        _save_scene_doc(snap.profile_name, scene, doc)
        return jsonify({"ok": True, "grid": grid_doc})

    @app.post("/api/update_anchor")
    def api_update_anchor():
        body = request.get_json(force=True)
        scene = body.get("scene", "battle")
        name = str(body["name"]).strip()
        strat = AnchorStrategy(body.get("strategy", "center"))
        rx, ry, rw, rh = [int(v) for v in body["rect"]]
        bgr = state_holder["bgr"]
        fh, fw = bgr.shape[:2]
        snap = provider.resolve(Size(fw, fh), scene)
        anc_dir = provider.profiles_dir / snap.profile_name / "anchors"
        anc_dir.mkdir(parents=True, exist_ok=True)
        tpl_rel = f"anchors/{name}.png"
        Image.fromarray(bgr[ry:ry + rh, rx:rx + rw, 2::-1]).save(provider.profiles_dir / snap.profile_name / tpl_rel)
        ctx = TransformContext(frame_size=Size(fw, fh), ref_size=snap.ref_size)
        r_ref = inverse_transform(Rect(float(rx), float(ry), float(rw), float(rh), CoordSpace.FRAME), CoordSpace.REFERENCE, ctx, strategy=strat)
        doc = _load_scene_doc(snap.profile_name, scene, snap.ref_size)
        anchors = [a for a in doc.get("anchors", []) if a.get("name") != name]
        anchors.append({
            "name": name,
            "template": tpl_rel,
            "ref_rect": list(r_ref.as_int_tuple()),
            "strategy": strat.value,
            "threshold": float(body.get("threshold", 0.85)),
            "search_margin": int(body.get("search_margin", 12)),
        })
        doc["anchors"] = anchors
        _save_scene_doc(snap.profile_name, scene, doc)
        return jsonify({"ok": True, "anchor": name, "template": tpl_rel})

    @app.post("/api/load_image")
    def api_load_image():
        body = request.get_json(force=True)
        p = Path(body["path"])
        if not p.is_file():
            return jsonify({"ok": False, "error": f"文件不存在: {p}"}), 404
        state_holder["bgr"] = _normalize_to_720(_load_bgr_image(p))
        state_holder["raw_size"] = None
        provider.invalidate()
        return jsonify({"ok": True, "frame_size": [state_holder["bgr"].shape[1], state_holder["bgr"].shape[0]]})

    @app.post("/api/capture_live")
    def api_capture_live():
        import ios.device as device

        with state_holder["ctrl_lock"]:
            try:
                ctrl = _get_or_connect_ctrl()
                frame, elapsed_ms = device.capture_once(ctrl, _wait_job)
            except Exception as exc:
                return jsonify({"ok": False, "error": str(exc)}), 400
            state_holder["bgr"] = frame
            state_holder["raw_size"] = list(ctrl.resolution)
            provider.invalidate()
            return jsonify({"ok": True, "frame_size": [frame.shape[1], frame.shape[0]], "elapsed_ms": round(elapsed_ms, 2)})

    @app.post("/api/disconnect")
    def api_disconnect():
        with state_holder["ctrl_lock"]:
            if state_holder["native_ctrl"] is not None:
                state_holder["native_ctrl"] = None
                state_holder["native_udid"] = None
                gc.collect()
        return jsonify({"ok": True})

    @app.post("/api/save_annotated")
    def api_save_annotated():
        body = request.get_json(force=True)
        scene = body.get("scene", "battle")
        out_path = Path(body.get("out", str(IOS_DIR / "evidence" / "universal" / "inspector_annotated.png")))
        bgr = state_holder["bgr"]
        fh, fw = bgr.shape[:2]
        snap = provider.resolve(Size(fw, fh), scene)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        render_annotated_image(bgr, snap).save(out_path)
        return jsonify({"ok": True, "path": str(out_path)})

    @app.post("/api/dry_run")
    def api_dry_run():
        body = request.get_json(force=True)
        jobset_path = Path(body["jobset"])
        bgr = state_holder["bgr"]
        fh, fw = bgr.shape[:2]
        snap = provider.resolve(Size(fw, fh), "battle")
        report = _dry_run_jobset(
            jobset_path,
            snap,
            table_idx=int(body.get("table", 0)),
            chain_kind=str(body.get("chain", "end")),
            is_boss=bool(body.get("boss", False)),
        )
        return jsonify({k: v for k, v in report.items() if k != "trajectories"})

    @app.post("/api/live_tap")
    def api_live_tap():
        body = request.get_json(force=True)
        if not body.get("confirmed"):
            return jsonify({"ok": False, "error": "需要明确确认 confirmed=true 才能发送实机点击"}), 400
        x, y = int(body["x"]), int(body["y"])
        bgr = state_holder["bgr"]
        fh, fw = bgr.shape[:2]
        if not (0 <= x < fw and 0 <= y < fh):
            return jsonify({"ok": False, "error": f"坐标越界 ({x}, {y})"}), 400
        with state_holder["ctrl_lock"]:
            try:
                ctrl = _get_or_connect_ctrl()
                _wait_job(ctrl.post_click(x, y))
            except Exception as exc:
                return jsonify({"ok": False, "error": str(exc)}), 400
        return jsonify({"ok": True, "tapped": [x, y]})

    @app.get("/api/export")
    def api_export():
        scene = request.args.get("scene", "battle")
        bgr = state_holder["bgr"]
        fh, fw = bgr.shape[:2]
        snap = provider.resolve(Size(fw, fh), scene)
        return jsonify(CoordinateProvider.build_runtime_payload(snap))

    @app.post("/api/import")
    def api_import():
        body = request.get_json(force=True)
        profile_name = str(body["profile"])
        scene = str(body["scene"])
        _save_scene_doc(profile_name, scene, body)
        return jsonify({"ok": True, "profile": profile_name, "scene": scene})

    # ---- Phase 4: Node Calibration Mode APIs ----
    def _build_node_cache():
        from ios.tools.audit_ios_nodes import run_audit, load_android_nodes, load_ios_overrides
        records, summary, _, _ = run_audit(write_files=False, check_upstream=False)
        a_nodes, _ = load_android_nodes()
        i_nodes, p_guard, reg = load_ios_overrides()
        return {
            "records": records,
            "by_name": {r["name"]: r for r in records},
            "summary": summary,
            "android": a_nodes,
            "ios": i_nodes,
            "guard": p_guard,
            "registry": reg,
        }

    node_cache = {"data": None}

    def _get_nodes():
        if node_cache["data"] is None:
            node_cache["data"] = _build_node_cache()
        return node_cache["data"]

    @app.get("/api/nodes/tasks")
    def api_node_tasks():
        nc = _get_nodes()
        return jsonify({"tasks": sorted(nc["summary"]["by_task"].keys())})

    @app.get("/api/nodes")
    def api_nodes_list():
        nc = _get_nodes()
        task = request.args.get("task", "").strip()
        status = request.args.get("status", "").strip()
        cat = request.args.get("category", "").strip()
        unadapted = request.args.get("unadapted", "") in ("1", "true", "yes")
        unverified = request.args.get("unverified", "") in ("1", "true", "yes")
        scene_kw = request.args.get("scene", "").strip().lower()
        search = request.args.get("search", "").strip().lower()
        out = []
        for r in nc["records"]:
            if task and task not in r["tasks"]:
                continue
            if status and r["status"] != status:
                continue
            if cat and r["category"] != cat:
                continue
            if unadapted and r["status"] != "pending-calibration":
                continue
            if unverified and r["status"] not in ("pending-calibration", "adapted", "simulated"):
                continue
            if scene_kw and scene_kw not in r["name"].lower() and scene_kw not in r["source_file"].lower():
                continue
            if search and search not in r["name"].lower():
                continue
            out.append(r)
        return jsonify({"total": len(out), "nodes": out[:500]})

    @app.get("/api/nodes/<name>")
    def api_node_detail(name: str):
        from ios.resource_adapter import ResourceAdapter
        nc = _get_nodes()
        rec = nc["by_name"].get(name)
        if not rec:
            return jsonify({"ok": False, "error": f"找不到节点 {name}"}), 404
        a_body = nc["android"].get(name, {}).get("body")
        i_info = nc["ios"].get(name)
        bgr = state_holder["bgr"]
        fh, fw = bgr.shape[:2]
        ov_all = ResourceAdapter().build_overrides(Size(fw, fh))
        return jsonify({
            "ok": True,
            "record": rec,
            "android_def": a_body,
            "ios_override": i_info,
            "effective_frame_override": ov_all.get(name),
        })

    @app.post("/api/nodes/<name>/test")
    def api_node_test(name: str):
        from maa.controller import CustomController
        from maa.resource import Resource
        from maa.tasker import Tasker
        from ios.resource_adapter import ResourceAdapter

        body = request.get_json(silent=True) or {}
        bgr = state_holder["bgr"]
        fh, fw = bgr.shape[:2]
        ov = ResourceAdapter().build_overrides(Size(fw, fh))
        if isinstance(body.get("roi"), list) and len(body["roi"]) == 4:
            ov.setdefault(name, {})["roi"] = [int(v) for v in body["roi"]]

        res = Resource()
        res.use_cpu()
        res.post_bundle(ROOT / "assets" / "resource").wait()
        if (IOS_DIR / "resources").is_dir():
            res.post_bundle(IOS_DIR / "resources").wait()
        res.override_pipeline(ov)

        class _BufCtrl(CustomController):
            def connect(self): return True
            def request_uuid(self): return "inspector"
            def screencap(self): return bgr

        ctrl = _BufCtrl()
        ctrl.post_connection().wait()
        tasker = Tasker()
        tasker.bind(res, ctrl)
        defn = res.get_node_object(name)
        if not defn:
            return jsonify({"ok": False, "error": f"Resource 中找不到节点 {name}"}), 404
        rec = defn.recognition
        job = tasker.post_recognition(rec.type, rec.param, bgr).wait()
        detail = job.get()
        rnode = detail.nodes[-1].recognition if detail and detail.nodes else None
        return jsonify({
            "ok": True,
            "node": name,
            "recognition": str(rec.type),
            "hit": bool(rnode and rnode.hit),
            "box": list(rnode.box) if rnode and rnode.hit and rnode.box else None,
            "raw_detail": rnode.raw_detail if rnode else None,
        })

    def _resolve_ios_target_file(name: str, body: Dict[str, Any], rec: Dict[str, Any]) -> Path:
        target_file = body.get("file") or rec.get("ios_override")
        if not target_file or not str(target_file).startswith("ios/resources/pipeline/"):
            sf = rec.get("source_file", "")
            if "endless_ref" in sf.casefold():
                target_file = "ios/resources/pipeline/endless.json"
            elif "general_action" in sf.casefold():
                target_file = "ios/resources/pipeline/general.json"
            elif "pos/" in sf or "star_game" in sf:
                target_file = "ios/resources/pipeline/home.json"
            else:
                target_file = "ios/resources/pipeline/daily.json"
        p = (ROOT / str(target_file)).resolve()
        allowed_root = (IOS_DIR / "resources" / "pipeline").resolve()
        if allowed_root not in p.parents:
            raise ValueError(f"禁止写入非 iOS Pipeline 路径: {target_file}")
        return p

    def _build_candidate_entry(name: str, body: Dict[str, Any], existing: Dict[str, Any]) -> Dict[str, Any]:
        entry = dict(existing)
        strat = str(body.get("strategy", entry.get("_ios_strategy", "center")))
        bgr = state_holder["bgr"]
        fh, fw = bgr.shape[:2]
        ctx = TransformContext(frame_size=Size(fw, fh), ref_size=Size(1558, 720))
        entry["_ios_strategy"] = strat
        if isinstance(body.get("roi"), list) and len(body["roi"]) == 4:
            rx, ry, rw, rh = [float(v) for v in body["roi"]]
            r_ref = inverse_transform(Rect(rx, ry, rw, rh, CoordSpace.FRAME), CoordSpace.REFERENCE, ctx, strategy=AnchorStrategy(strat))
            entry["roi"] = list(r_ref.as_int_tuple())
        if isinstance(body.get("target"), list) and len(body["target"]) == 4:
            tx, ty, tw, th = [float(v) for v in body["target"]]
            t_ref = inverse_transform(Rect(tx, ty, tw, th, CoordSpace.FRAME), CoordSpace.REFERENCE, ctx, strategy=AnchorStrategy(strat))
            entry["target"] = list(t_ref.as_int_tuple())
        return entry

    node_backups: Dict[str, Dict[str, Any]] = {}

    @app.post("/api/nodes/<name>/preview")
    def api_node_preview(name: str):
        body = request.get_json(force=True)
        nc = _get_nodes()
        rec = nc["by_name"].get(name)
        if not rec:
            return jsonify({"ok": False, "error": f"找不到节点 {name}"}), 404
        try:
            p = _resolve_ios_target_file(name, body, rec)
        except ValueError as exc:
            return jsonify({"ok": False, "error": str(exc)}), 400
        doc = json.loads(p.read_text(encoding="utf-8")) if p.is_file() else {}
        before = doc.get(name)
        after = _build_candidate_entry(name, body, before or {})
        return jsonify({"ok": True, "file": p.relative_to(ROOT).as_posix(), "before": before, "after": after})

    @app.post("/api/nodes/<name>/save")
    def api_node_save(name: str):
        body = request.get_json(force=True)
        nc = _get_nodes()
        rec = nc["by_name"].get(name)
        if not rec:
            return jsonify({"ok": False, "error": f"找不到节点 {name}"}), 404
        try:
            p = _resolve_ios_target_file(name, body, rec)
        except ValueError as exc:
            return jsonify({"ok": False, "error": str(exc)}), 400
        doc = json.loads(p.read_text(encoding="utf-8")) if p.is_file() else {}
        reg_path = IOS_DIR / "profiles" / "node_registry.json"
        reg_doc = json.loads(reg_path.read_text(encoding="utf-8")) if reg_path.is_file() else {"version": 1, "nodes": {}}
        node_backups[name] = {
            "file": str(p),
            "had_node": name in doc,
            "node_before": doc.get(name),
            "had_reg": name in reg_doc.get("nodes", {}),
            "reg_before": reg_doc.get("nodes", {}).get(name),
        }
        entry = _build_candidate_entry(name, body, doc.get(name, {}))
        doc[name] = entry
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(json.dumps(doc, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

        reg_doc.setdefault("nodes", {})[name] = {
            "status": str(body.get("status", "verified-offline")),
            "evidence": str(body.get("evidence", "layout_inspector")),
            "reason": str(body.get("reason", "通过 Layout Inspector 节点级校准保存")),
        }
        reg_path.write_text(json.dumps(reg_doc, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        node_cache["data"] = None
        return jsonify({"ok": True, "file": p.relative_to(ROOT).as_posix(), "override": entry})

    @app.post("/api/nodes/<name>/rollback")
    def api_node_rollback(name: str):
        bk = node_backups.pop(name, None)
        if not bk:
            return jsonify({"ok": False, "error": f"没有可回退的备份: {name}"}), 404
        p = Path(bk["file"])
        doc = json.loads(p.read_text(encoding="utf-8")) if p.is_file() else {}
        if bk["had_node"]:
            doc[name] = bk["node_before"]
        else:
            doc.pop(name, None)
        p.write_text(json.dumps(doc, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        reg_path = IOS_DIR / "profiles" / "node_registry.json"
        reg_doc = json.loads(reg_path.read_text(encoding="utf-8")) if reg_path.is_file() else {"version": 1, "nodes": {}}
        if bk["had_reg"]:
            reg_doc.setdefault("nodes", {})[name] = bk["reg_before"]
        else:
            reg_doc.get("nodes", {}).pop(name, None)
        reg_path.write_text(json.dumps(reg_doc, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        node_cache["data"] = None
        return jsonify({"ok": True, "rolled_back": name})

    @app.post("/api/nodes/batch_save")
    def api_nodes_batch_save():
        body = request.get_json(force=True)
        items = body.get("items", [])
        results = []
        for item in items:
            with app.test_request_context(f"/api/nodes/{item['name']}/save", method="POST", json=item):
                resp = api_node_save(item["name"])
                results.append(resp.get_json())
        return jsonify({"ok": True, "count": len(results), "results": results})

    return app


def cmd_serve(args) -> int:
    app = create_inspector_app(image_path=args.image, udid=args.udid)
    print(f"[LayoutInspector] Serving at http://{args.host}:{args.port}")
    app.run(host=args.host, port=args.port, debug=False)
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="cmd", required=True)

    s_serve = sub.add_parser("serve", help="启动 Web Layout Inspector")
    s_serve.add_argument("--host", default="127.0.0.1")
    s_serve.add_argument("--port", type=int, default=8765)
    s_serve.add_argument("--image", help="离线截图路径")
    s_serve.add_argument("--udid", help="USB 设备 UDID")

    s_shot = sub.add_parser("shot", help="从已连接 iOS 设备截取一帧 720p 截图")
    s_shot.add_argument("--udid")
    s_shot.add_argument("--out", default=str(IOS_DIR / "evidence" / "universal"))

    measure = sub.add_parser("measure", help="校验真机测量数据，--apply 保存独立记录")
    measure.add_argument("--image", required=True)
    measure.add_argument("--node", required=True)
    measure.add_argument("--fields", required=True, help="实测 roi、target 或 begin/end 的 JSON")
    measure.add_argument("--apply", action="store_true")

    s_check = sub.add_parser("check", help="检查截图布局、场景识别与坐标解析")
    s_check.add_argument("--image", required=True)
    s_check.add_argument("--scene", default="auto")
    s_check.add_argument("--world")

    s_exp = sub.add_parser("export-coords", help="导出任意目标分辨率的 FrameSpace 坐标表")
    s_exp.add_argument("--width", type=int, required=True)
    s_exp.add_argument("--height", type=int, default=720)
    s_exp.add_argument("--scene", default="battle")
    s_exp.add_argument("--world")
    s_exp.add_argument("--profile")
    s_exp.add_argument("--out")

    s_ren = sub.add_parser("render", help="在截图上叠加渲染卡槽/45网格/神器/ROI标注")
    s_ren.add_argument("--image", required=True)
    s_ren.add_argument("--scene", default="battle")
    s_ren.add_argument("--world")
    s_ren.add_argument("--out", required=True)

    s_dry = sub.add_parser("dry-run", help="Dry Run 解析作业集链路并渲染轨迹")
    s_dry.add_argument("--jobset", required=True)
    s_dry.add_argument("--image", required=True)
    s_dry.add_argument("--table", type=int, default=0)
    s_dry.add_argument("--chain", choices=("once", "loop", "end"), default="end")
    s_dry.add_argument("--boss", action="store_true")
    s_dry.add_argument("--world")
    s_dry.add_argument("--out")

    s_aud = sub.add_parser("audit-nodes", help="运行全量 Pipeline 节点覆盖率审计")
    s_aud.add_argument("--check-upstream", action="store_true")
    return parser


def main(argv: Optional[List[str]] = None) -> int:
    args = build_parser().parse_args(argv)
    if args.cmd == "serve":
        return cmd_serve(args)
    if args.cmd == "shot":
        return cmd_shot(args)
    if args.cmd == "measure":
        return cmd_measure(args)
    if args.cmd == "check":
        return cmd_check(args)
    if args.cmd == "export-coords":
        return cmd_export_coords(args)
    if args.cmd == "render":
        return cmd_render(args)
    if args.cmd == "dry-run":
        return cmd_dry_run(args)
    if args.cmd == "audit-nodes":
        from ios.tools.audit_ios_nodes import run_audit
        _, summary, _, issues = run_audit(write_files=True, check_upstream=args.check_upstream)
        print(json.dumps(summary, ensure_ascii=False, indent=2))
        return 1 if (args.check_upstream and issues) else 0
    return 1


if __name__ == "__main__":
    sys.exit(main())
