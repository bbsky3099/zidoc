import os
import datetime
import re
import time
import tkinter as tk
from tkinter import ttk, filedialog, messagebox, scrolledtext
import platform
import subprocess
import json
import hashlib

# ==================== 配置区域 ====================
# 指定目标文件夹路径（存放检具图片的根目录）
root_dir = r"E:\github\zidoc\螺纹规清单"

# 指定输出文件夹路径（JS文件和状态文件输出位置）
output_dir = r"E:\github\zidoc"

# 备份文件夹路径（存放带时间戳的历史备份）
backup_dir = os.path.join(output_dir, "backup")

# 状态记录文件路径（记录每个检具编号对应的图片文件，用于增量更新）
state_file = os.path.join(output_dir, "gauge_state.json")

# 指定要遍历的文件夹名称及对应类型
folders_config = [
    {'folder': '非公制内螺纹牙规清单表', 'type': '非公制内螺纹牙规', 'prefix': 'TSH_GZ_TG'},
    {'folder': '非公制外螺纹环规清单表', 'type': '非公制外螺纹环规', 'prefix': 'TSH_GZ_TR'},
    {'folder': '公制内螺纹牙规清单表',   'type': '公制内螺纹牙规',   'prefix': 'TSH_GZ_TG'},
    {'folder': '公制外螺纹环规清单表',   'type': '公制外螺纹环规',   'prefix': 'TSH_GZ_TR'},
]

print(f"目标文件夹路径: {root_dir}")
print(f"输出文件夹路径: {output_dir}")
print(f"备份文件夹路径: {backup_dir}")
print(f"状态文件路径: {state_file}")

# ==================== 4.1 编号唯一补丁配置 ====================
# 检具名称规则与 4.0 完全一致（clean_file_name 原样保留），此处只影响「编号」。
# 名称清理后相同的多个文件（如 xxx.jpg 与 xxx(1).jpg）是否分配不同流水号。
#   True  = 同名的第 2、3 把顺延取号，编号唯一（推荐）
#   False = 恢复 4.0 行为（共用同一编号，会重复）
UNIQUE_ID_ENABLED = True
# 写出 gaugeData.js 前做最后一遍全表查重，仍重复则追加 -2/-3 并在日志提示
ENABLE_FINAL_DEDUP = True
# ============================================================

# 图片扩展名
IMAGE_EXTS = ('.png', '.jpg', '.jpeg', '.gif', '.bmp')

# ==================== 工具函数 ====================

def open_file_in_explorer(file_path):
    """在文件资源管理器中打开指定文件所在的目录并选中该文件"""
    try:
        if not os.path.exists(file_path):
            print(f"文件不存在: {file_path}")
            return
        directory = os.path.dirname(file_path)
        system = platform.system()
        if system == "Windows":
            subprocess.run(f'explorer /select,"{os.path.normpath(file_path)}"', shell=True)
        elif system == "Darwin":
            subprocess.run(["open", "-R", file_path])
        elif system == "Linux":
            for cmd in [["nautilus", "--select", file_path],
                        ["dolphin", "--select", file_path],
                        ["thunar", directory]]:
                try:
                    subprocess.run(cmd)
                    break
                except FileNotFoundError:
                    continue
            else:
                subprocess.run(["xdg-open", directory])
        else:
            print(f"不支持的操作系统: {system}")
        print(f"已在文件资源管理器中打开: {file_path}")
    except Exception as e:
        print(f"打开文件资源管理器时出错: {str(e)}")
        try:
            directory = os.path.dirname(file_path)
            if platform.system() == "Windows":
                os.startfile(directory)
            else:
                subprocess.run(["xdg-open", directory])
        except Exception as e2:
            print(f"打开目录也失败: {str(e2)}")


def extract_m_number(file_name):
    """提取文件名中 M 后面的数字，用于公制螺纹排序"""
    match = re.search(r'M(\d+)', file_name)
    return int(match.group(1)) if match else float('inf')


def clean_file_name(file_name):
    """清理文件名（去掉扩展名和多余符号）"""
    return os.path.splitext(file_name)[0]\
        .replace('（', '(').replace('）', ')')\
        .replace('\u201c', '/').replace('\u201d', '/') \
        .replace('\u02ba', '/').replace('\u2033', '/').replace('\u2036', '/') \
        .replace('"', '/').replace("'", '/') \
        .replace('//', '/').replace('  ', ' ')\
        .replace('(1)', '').replace('（1）', '')\
        .replace('(2)', '').replace('（2）', '')\
        .replace('(3)', '').replace('（3）', '')\
        .replace('(4)', '').replace('（4）', '')\
        .replace('(5)', '').replace('（5）', '')


def get_file_hash(file_path):
    """计算文件的 MD5 哈希值，用于检测文件内容是否变化"""
    hasher = hashlib.md5()
    try:
        with open(file_path, 'rb') as f:
            for chunk in iter(lambda: f.read(8192), b''):
                hasher.update(chunk)
        return hasher.hexdigest()
    except Exception:
        return None


def load_state(state_file):
    """
    加载上一次保存的状态记录。
    状态记录结构:
    {
        "非公制内螺纹牙规清单表": {
            "next_counter": 125,
            "entries": {
                "0-80 UNF 2B": {
                    "counter": 1,
                    "rel_path": "...",
                    "file_hash": "..."
                }
            }
        }
    }
    """
    if os.path.exists(state_file):
        try:
            with open(state_file, 'r', encoding='utf-8') as f:
                return json.load(f)
        except Exception as e:
            print(f"⚠️ 状态文件读取失败，将重新初始化: {e}")
    state = {}
    for cfg in folders_config:
        folder = cfg['folder']
        state[folder] = {
            'next_counter': 1,
            'entries': {}
        }
    return state


def save_state(state_file, state):
    """保存状态记录到文件"""
    with open(state_file, 'w', encoding='utf-8') as f:
        json.dump(state, f, ensure_ascii=False, indent=2)


# ==================== 4.1 新增：仅用于编号分配，不影响名称 ====================

def _to_int(v, default=None):
    try:
        return int(v)
    except Exception:
        return default


def norm_spec_key(name):
    """规格归一化：仅用于判断“是不是同一把规”，不用于显示名称"""
    s = clean_file_name(name).upper().replace('\u00d7', 'X')
    s = re.sub(r'[\s\u3000]+', '', s)
    s = re.sub(r'\-+', '-', s)
    return s.strip('-/')


def migrate_state(st):
    """旧状态（entries：以名称为键）→ 新状态（files：以相对路径为键）
    已发出的编号全部保留，不会漂移。"""
    for cfg in folders_config:
        folder = cfg['folder']
        fs = st.get(folder) or {}
        if 'files' in fs and isinstance(fs.get('files'), dict):
            fs.setdefault('next_counter', 1)
            fs.setdefault('seq', {})
            continue
        old_entries = fs.get('entries', {}) or {}
        fs['next_counter'] = _to_int(fs.get('next_counter'), 1)
        seq = {}
        files = {}
        for nm, ent in old_entries.items():
            c = _to_int(ent.get('counter'), None)
            if c is None:
                continue
            rp = (ent.get('rel_path') or '').replace(os.sep, '/')
            key = rp or ('__legacy__/' + nm)
            files[key] = {'counter': c, 'rel_path': rp,
                          'file_hash': ent.get('file_hash', ''),
                          'name': clean_file_name(nm)}
            k = norm_spec_key(nm)
            seq[k] = max(seq.get(k, 0), c)
        if fs['next_counter'] <= max(seq.values() or [0]):
            fs['next_counter'] = max(seq.values() or [0]) + 1
        fs['seq'] = seq
        fs['files'] = files
        fs.pop('entries', None)
        st[folder] = fs
    return st


# ==================== 核心逻辑 ====================

# 加载上一次的状态（4.1：自动迁移旧结构，保留历史编号）
state = migrate_state(load_state(state_file))

for cfg in folders_config:
    folder = cfg['folder']
    state.setdefault(folder, {'next_counter': 1, 'seq': {}, 'files': {}})

if not os.path.exists(output_dir):
    try:
        os.makedirs(output_dir)
        print(f"\u2705 创建输出目录: {output_dir}")
    except Exception as e:
        print(f"\u274c 创建输出目录失败: {str(e)}")
        messagebox.showerror("错误", f"创建输出目录失败: {str(e)}")

if not os.path.exists(backup_dir):
    try:
        os.makedirs(backup_dir)
        print(f"\U0001f4c1 创建备份文件夹: {backup_dir}")
    except Exception as e:
        print(f"备份文件夹创建失败: {e}")
else:
    print(f"\U0001f4c1 备份文件夹已存在: {backup_dir}")

# ---------- 扫描当前文件（名称仍用 4.0 的 clean_file_name） ----------
current_files = {}
for cfg in folders_config:
    folder = cfg['folder']
    folder_path = os.path.join(root_dir, folder)
    file_list = []
    if os.path.exists(folder_path):
        for subdir, dirs, _files in os.walk(folder_path):
            for file in _files:
                if file.lower().endswith(IMAGE_EXTS):
                    abs_path = os.path.join(subdir, file)
                    rel_path = os.path.relpath(abs_path, output_dir).replace(os.sep, '/')
                    file_list.append({
                        'file': file,
                        'clean_name': clean_file_name(file),
                        'abs_path': abs_path,
                        'rel_path': rel_path,
                        'hash': get_file_hash(abs_path),
                    })
    current_files[folder] = file_list

for cfg in folders_config:
    if '公制' in cfg['type']:
        current_files[cfg['folder']].sort(key=lambda x: extract_m_number(x['clean_name']))

# ---------- 编号分配（4.1：按图片绑定，同规格顺延，保证唯一） ----------
data = []
changes_made = []

for cfg in folders_config:
    folder = cfg['folder']
    item_type = cfg['type']
    prefix = cfg['prefix']
    fs = state[folder]
    files_map = fs.setdefault('files', {})
    seq_map = fs.setdefault('seq', {})
    fs['next_counter'] = _to_int(fs.get('next_counter'), 1)

    seen_key = {}
    current_keys = set()

    def alloc(raw_name):
        """取该规格的流水号：首次用号段顺延，之后依次 +1"""
        k = norm_spec_key(raw_name)
        c = seen_key.get(k)
        if c is None:
            if UNIQUE_ID_ENABLED:
                c = max(seq_map.get(k, 0), fs['next_counter'])
            else:
                c = max(seq_map.get(k, 0), 1)
            seen_key[k] = c
            seq_map[k] = c
            fs['next_counter'] = max(fs['next_counter'], c + 1)
        else:
            c = c + 1 if UNIQUE_ID_ENABLED else c
            seen_key[k] = c
            seq_map[k] = max(seq_map.get(k, 0), c)
            fs['next_counter'] = max(fs['next_counter'], c + 1)
        return c

    for f in current_files[folder]:
        key = f['rel_path']
        current_keys.add(key)
        rec = files_map.get(key)
        if rec:
            old_hash = rec.get('file_hash', '')
            if f['hash'] != old_hash:
                rec['file_hash'] = f['hash']
                changes_made.append(
                    f"\U0001f4dd 更新: [{item_type}] {f['clean_name']} "
                    f"(编号不变: {rec.get('counter'):03d})")
        else:
            moved = None
            for k, v in files_map.items():
                if k not in current_keys and v.get('file_hash')                         and v.get('file_hash') == f['hash']:
                    moved = k
                    break
            if moved:
                rec = files_map.pop(moved)
                c = _to_int(rec.get('counter'), None)
                if c is None:
                    c = alloc(f['file'])
                rec['counter'] = c
                k2 = norm_spec_key(rec.get('name') or f['file'])
                seq_map[k2] = max(seq_map.get(k2, 0), c)
            else:
                c = alloc(f['file'])
                rec = {'counter': c, 'rel_path': f['rel_path'],
                       'file_hash': f['hash'], 'name': f['clean_name']}
                same = sum(1 for v in files_map.values()
                           if norm_spec_key(v.get('name') or '') == norm_spec_key(f['file']))
                note = f"（同规格第{same + 1}把，顺延取号）" if same else ""
                changes_made.append(
                    f"\u2705 新增: [{item_type}] {f['clean_name']} → 编号 {c:03d}{note}")
            files_map[key] = rec
        rec['name'] = f['clean_name']
        rec['rel_path'] = f['rel_path']
        k2 = norm_spec_key(f['file'])
        seq_map[k2] = max(seq_map.get(k2, 0), _to_int(rec.get('counter'), 0))

    # 删除（含重命名导致的旧 key）：编号标记为无效，不回收
    for key in sorted(k for k in files_map if k not in current_keys):
        rec = files_map[key]
        c = _to_int(rec.get('counter'), None)
        renamed = False
        if c is not None:
            for f in current_files[folder]:
                if f['hash'] and f['hash'] == rec.get('file_hash'):
                    renamed = True
                    break
        if renamed:
            continue
        changes_made.append(
            f"\u274c 删除: [{item_type}] {clean_file_name(rec.get('name') or key)} "
            f"→ 编号 {c:03d if c is not None else 0} 标记为无效")
        data.append({
            'type': item_type,
            'fileName': clean_file_name(rec.get('name') or key),
            'instrumentNumber': f"{prefix}-【{clean_file_name(rec.get('name') or key)}】-{c:03d}"
            if c is not None else f"{prefix}-【{clean_file_name(rec.get('name') or key)}】",
            'imagePath': rec.get('rel_path', ''),
            'status': 'invalid',
        })
    for k in list(files_map):
        if k not in current_keys:
            files_map.pop(k)

    for f in current_files[folder]:
        rec = files_map[f['rel_path']]
        c = _to_int(rec.get('counter'), 0)
        data.append({
            'type': item_type,
            'fileName': f['clean_name'],
            'instrumentNumber': f"{prefix}-【{f['clean_name']}】-{c:03d}",
            'imagePath': f['rel_path'],
            'status': 'valid',
        })

# ---------- 最终查重兜底 ----------
if ENABLE_FINAL_DEDUP:
    seen = {}
    for item in data:
        if item.get('status') != 'valid':
            continue
        num = item['instrumentNumber']
        if num in seen:
            n = 2
            while f"{num}-{n}" in seen:
                n += 1
            seen[f"{num}-{n}"] = True
            item['instrumentNumber'] = f"{num}-{n}"
            changes_made.append(f"\u26a0\ufe0f 兜底改号: {num} → {item['instrumentNumber']}"
                                f"（{item.get('type')} {item.get('fileName')}）")
        else:
            seen[num] = True

if changes_made:
    print(f"\n========== 本次变更记录（共 {len(changes_made)} 条）==========")
    for change in changes_made:
        print(change)
    print("==========================================\n")
else:
    print("\n\u2728 未检测到任何变更，文件列表与上次一致\n")

save_state(state_file, state)
print(f"\u2705 状态文件已保存: {state_file}")

# ==================== 输出 JS 文件 ====================

timestamp = time.strftime("%Y%m%d_%H%M%S")

# 带时间戳的备份文件 → 放入 backup 文件夹
backup_file = os.path.join(backup_dir, f"gaugeData_{timestamp}.js")

# 固定名称文件 → 仍在 output_dir 根目录供 HTML 引用
fixed_output_file = os.path.join(output_dir, "gaugeData.js")

def write_js_file(f_path, data):
    """写入 JS 文件"""
    with open(f_path, 'w', encoding='utf-8') as f:
        f.write(PROTECTION_JS)
        f.write("const gaugeData = [\n")
        for i, item in enumerate(data):
            def _j(v):
                return (str(v).replace('\\', '/').replace('"', '\\"')
                        .replace('\r', '').replace('\n', ''))
            line = (
                f'{{ type: "{_j(item["type"])}", '
                f'fileName: "{_j(item["fileName"])}", '
                f'instrumentNumber: "{_j(item["instrumentNumber"])}", '
                f'imagePath: "{_j(item["imagePath"])}", '
                f'status: "{item["status"]}" }}'
            )
            if i < len(data) - 1:
                line += ','
            f.write(line + '\n')
        f.write("];\n")
        f.write(PAGE_LOGIC_JS)


# 保护代码（右键菜单、F12等禁用 + 返回首页按钮）

timestamp = time.strftime("%Y%m%d_%H%M%S")

# 带时间戳的备份文件 → 放入 backup 文件夹
backup_file = os.path.join(backup_dir, f"gaugeData_{timestamp}.js")

# 固定名称文件 → 仍在 output_dir 根目录供 HTML 引用
fixed_output_file = os.path.join(output_dir, "gaugeData.js")

def write_js_file(f_path, data):
    """写入 JS 文件"""
    with open(f_path, 'w', encoding='utf-8') as f:
        f.write(PROTECTION_JS)
        f.write("const gaugeData = [\n")
        for i, item in enumerate(data):
            def _j(v):
                return (str(v).replace('\\', '/').replace('"', '\\"')
                        .replace('\r', '').replace('\n', ''))
            line = (
                f'{{ type: "{_j(item["type"])}", '
                f'fileName: "{_j(item["fileName"])}", '
                f'instrumentNumber: "{_j(item["instrumentNumber"])}", '
                f'imagePath: "{_j(item["imagePath"])}", '
                f'status: "{item["status"]}" }}'
            )
            if i < len(data) - 1:
                line += ','
            f.write(line + '\n')
        f.write("];\n")
        f.write(PAGE_LOGIC_JS)


# 保护代码（右键菜单、F12等禁用 + 返回首页按钮）
PROTECTION_JS = r'''// ================= 返回首页按钮 =================
(function() {
    if (document.getElementById('home-nav-btn')) return;
    const btn = document.createElement('button');
    btn.id = 'home-nav-btn';
    btn.innerHTML = '🏠 返回首页';
    btn.style.cssText = `
        position: fixed; bottom: 50px; right: 20px;
        background: #2563eb; color: white; border: none;
        padding: 10px 20px; border-radius: 8px; font-size: 14px; font-weight: bold;
        cursor: pointer; box-shadow: 0 4px 12px rgba(37,99,235,0.3);
        z-index: 9999; font-family: -apple-system,BlinkMacSystemFont,"Segoe UI",sans-serif;
        transition: all 0.3s ease; display: flex; align-items: center; gap: 6px;
        user-select: none; -webkit-user-select: none;
    `;
    btn.onmouseover = () => { btn.style.background='#1d4ed8'; btn.style.transform='translateY(-3px)'; btn.style.boxShadow='0 6px 16px rgba(37,99,235,0.4)'; };
    btn.onmouseout = () => { btn.style.background='#2563eb'; btn.style.transform='translateY(0)'; btn.style.boxShadow='0 4px 12px rgba(37,99,235,0.3)'; };
    btn.onclick = () => {
        const path = window.location.pathname;
        const lastSlashIndex = path.lastIndexOf('/');
        const basePath = lastSlashIndex > 0 ? path.substring(0, lastSlashIndex + 1) : '';
        window.location.replace(basePath + 'index.html');
    };
    document.body.appendChild(btn);
})();

// 禁用右键菜单
document.addEventListener('contextmenu', function(e) {
    e.preventDefault();
    removeExistingTooltip();
    const msgs = [
        "👋 嘿，这里没有隐藏菜单哦！",
        "✨ 这个区域有点害羞，不喜欢被右键点击呢~",
        "🎯 哎呀，这个操作在这里不适用哦！",
        "💫 这里没有什么特别的，继续浏览吧！",
        "🌸 好奇的探索者，试试其他操作吧！",
        "🎨 创意保护模式已开启，无法使用右键~"
    ];
    showTooltip(msgs[Math.floor(Math.random()*msgs.length)], e.clientX, e.clientY);
    return false;
});

// 禁用查看源码快捷键
document.addEventListener('keydown', function(e) {
    let prevent = false, msg = "";
    if (e.key==='F12') { prevent=true; msg="🔍 这个按键在这里有其他用途哦！"; }
    if (e.ctrlKey && e.key==='u') { prevent=true; msg="🔮 源代码是魔法师的秘密，暂时不能公开哦！"; }
    if (e.ctrlKey&&e.shiftKey&&e.key==='I') { prevent=true; msg="🎪 这个组合键会召唤小精灵，但今天它们休息了~"; }
    if (e.ctrlKey&&e.shiftKey&&e.key==='J') { prevent=true; msg="📝 这个快捷键正在参加茶话会，稍点再来试试~"; }
    if (e.ctrlKey&&e.shiftKey&&e.key==='C') { prevent=true; msg="🎨 这个功能正在创作新作品，稍后再来查看~"; }
    if ((e.metaKey||e.ctrlKey)&&e.altKey&&e.key==='U') { prevent=true; msg="🔮 源代码是魔法师的秘密，暂时不能公开哦！"; }
    if ((e.metaKey||e.ctrlKey)&&e.altKey&&e.key==='I') { prevent=true; msg="🎪 这个组合键会召唤小精灵，但今天它们休息了~"; }
    if ((e.metaKey||e.ctrlKey)&&e.altKey&&e.key==='C') { prevent=true; msg="🎨 这个功能正在创作新作品，稍后再来查看~"; }
    if ((e.metaKey||e.ctrlKey)&&e.key==='u') { prevent=true; msg="🔮 源代码是魔法师的秘密，暂时不能公开哦！"; }
    if ((e.ctrlKey||e.metaKey)&&e.key==='p') { prevent=true; msg="🔎 搜索功能暂时无法使用，请稍后再试~"; }
    if (e.altKey && e.key==='F') { setTimeout(checkDevTools, 100); }
    if (prevent) { e.preventDefault(); e.stopPropagation(); removeExistingTooltip(); showTooltip(msg, innerWidth/2, innerHeight/3); return false; }
});

// 防止 view-source
const _hrefDesc = Object.getOwnPropertyDescriptor(Location.prototype,'href');
if (_hrefDesc && _hrefDesc.set) {
    const _orig = _hrefDesc.set;
    Object.defineProperty(Location.prototype,'href',{ set(v){ if(v&&v.toString().startsWith('view-source:')){removeExistingTooltip();showTooltip("🔮 源代码是魔法师的秘密，暂时不能公开哦！",innerWidth/2,innerHeight/3);return;} _orig.call(this,v); } });
}
document.addEventListener('DOMContentLoaded', function() {
    if (window.location.protocol==='view-source:') window.location.href='/';
});
let _devOpen=false;
function checkDevTools(){ const w=outerWidth-innerWidth>200, h=outerHeight-innerHeight>200; if(w||h){ if(!_devOpen){_devOpen=true;removeExistingTooltip();showTooltip("🔄 页面需要刷新以保持最佳体验~",innerWidth/2,innerHeight/3);setTimeout(()=>location.reload(),1500);} }else{_devOpen=false;} }
setInterval(checkDevTools,1000);
(function(){ const ms=['log','warn','error','info','debug']; ms.forEach(m=>{const o=console[m];console[m]=function(){o.apply(console,arguments);};}); Object.defineProperty(window,'addEventListener',{value:window.addEventListener,writable:false,configurable:false}); Object.defineProperty(document,'addEventListener',{value:document.addEventListener,writable:false,configurable:false}); })();
function showTooltip(message,x,y){ const t=document.createElement('div'); t.id='friendly-tooltip'; t.style.cssText=`position:fixed;left:${x}px;top:${y}px;background:rgba(0,0,0,0.85);color:white;padding:12px 16px;border-radius:8px;font-size:14px;font-family:'Segoe UI',Tahoma,Geneva,Verdana,sans-serif;box-shadow:0 4px 12px rgba(0,0,0,0.3);z-index:10000;max-width:280px;text-align:center;animation:fadeInOut 3s ease-in-out forwards;transform:translate(-50%,-100%);margin-top:-10px;`; t.innerHTML=`${message}<div style="position:absolute;bottom:-8px;left:50%;transform:translateX(-50%);width:0;height:0;border-left:8px solid transparent;border-right:8px solid transparent;border-top:8px solid rgba(0,0,0,0.85);"></div>`; const s=document.createElement('style'); if(!document.getElementById('tooltip-animation')){s.id='tooltip-animation';s.textContent=`@keyframes fadeInOut{0%{opacity:0;transform:translate(-50%,-100%) scale(0.8);}15%{opacity:1;transform:translate(-50%,-100%) scale(1);}85%{opacity:1;transform:translate(-50%,-100%) scale(1);}100%{opacity:0;transform:translate(-50%,-100%) scale(0.8);}}`;document.head.appendChild(s);} document.body.appendChild(t); setTimeout(()=>{if(t.parentNode)t.parentNode.removeChild(t);},3000); }
function removeExistingTooltip(){ const e=document.getElementById('friendly-tooltip'); if(e)e.parentNode.removeChild(e); }
window.addEventListener('load',function(){ console.log("🔒 创意保护模式已激活"); const fn=document.createElement('div'); fn.style.cssText='position:fixed;bottom:10px;right:10px;background:rgba(0,0,0,0.7);color:white;padding:5px 10px;border-radius:5px;font-size:12px;z-index:10000;'; fn.textContent='🔒 安全浏览模式'; document.body.appendChild(fn); document.addEventListener('keydown',e=>{ if(e.altKey)setTimeout(checkDevTools,100); }); });
'''

# 页面逻辑代码（渲染表格、筛选、搜索、状态显示、模态框）
# ✅ V2.2 修复：筛选/搜索切换时计数器实时同步
PAGE_LOGIC_JS = r'''
// 提取M编号
function extractMNumber(fileName) {
    const m = fileName.match(/M(\d+)/);
    return m ? parseInt(m[1]) : 0;
}

// 状态样式映射
function statusHTML(status) {
    if (status === 'valid') {
        return '<span class="status-valid"><i class="fas fa-check-circle"></i> 有效</span>';
    } else {
        return '<span class="status-invalid"><i class="fas fa-times-circle"></i> 无效</span>';
    }
}

// ✅ 全局：当前正在显示的数据集
let currentData = [];

// 渲染表格 + 更新计数器
function renderTable(data) {
    const tbody = document.getElementById('table-body');
    tbody.innerHTML = '';

    // 排序：公制按M编号，其他按类型
    const sorted = [...data].sort((a, b) => {
        if (a.type.includes("公制") && b.type.includes("公制")) {
            return extractMNumber(a.fileName) - extractMNumber(b.fileName);
        }
        return a.type.localeCompare(b.type);
    });

    sorted.forEach((item, idx) => {
        const tr = document.createElement('tr');
        if (item.status === 'invalid') tr.classList.add('row-invalid');

        const isMetric = item.type.includes("公制");
        const nameDisplay = isMetric
            ? `<span style="color:#b21f1f;font-weight:bold;">${item.fileName}</span>`
            : item.fileName;

        let actionCell;
        if (item.status === 'valid') {
            actionCell = `<button class="view-btn" data-idx="${idx}"><i class="fas fa-eye"></i> <span>查看图片</span></button>`;
        } else {
            actionCell = `<span class="text-muted"><i class="fas fa-image-slash"></i> 图片已删除</span>`;
        }

        tr.innerHTML = `
            <td>${idx + 1}</td>
            <td>${item.type}</td>
            <td>${nameDisplay}</td>
            <td>${item.instrumentNumber}</td>
            <td>${statusHTML(item.status)}</td>
            <td>${actionCell}</td>
        `;
        tbody.appendChild(tr);
    });

    // ✅ 计数器基于当前传入的数据计算
    const validCount   = data.filter(d => d.status === 'valid').length;
    const invalidCount = data.filter(d => d.status === 'invalid').length;
    const totalCount   = data.length;

    document.getElementById('total-counter').textContent  = validCount;
    document.getElementById('invalid-counter').textContent = invalidCount;
    document.getElementById('all-counter').textContent    = totalCount;

    // 绑定查看按钮
    document.querySelectorAll('.view-btn').forEach(btn => {
        btn.addEventListener('click', function() {
            const idx = parseInt(this.getAttribute('data-idx'));
            showImageModal(sorted[idx]);
        });
    });
}

// 显示图片模态框
function showImageModal(item) {
    const modal = document.getElementById('image-modal');
    const img = document.getElementById('modal-image');
    const title = document.getElementById('image-title');
    img.src = item.imagePath;
    title.textContent = `${item.type} - ${item.fileName}`;
    modal.style.display = 'flex';
}

// 初始化
document.addEventListener('DOMContentLoaded', function() {
    const now = new Date();
    const dateStr = `${now.getFullYear()}-${(now.getMonth()+1).toString().padStart(2,'0')}-${now.getDate().toString().padStart(2,'0')}`;
    const ud = document.getElementById('update-date');
    if (ud) ud.textContent = dateStr;

    // ✅ 初始化当前数据集
    currentData = [...gaugeData];
    renderTable(currentData);

    // ✅ 类型筛选
    const typeFilter = document.getElementById('type-filter');
    if (typeFilter) {
        typeFilter.addEventListener('change', function() {
            const v = this.value;
            if (v === 'all') {
                currentData = [...gaugeData];
            } else {
                currentData = gaugeData.filter(d => d.type === v);
            }
            renderTable(currentData);
        });
    }

    // ✅ 状态筛选
    const statusFilter = document.getElementById('status-filter');
    if (statusFilter) {
        statusFilter.addEventListener('change', function() {
            const v = this.value;
            if (v === 'all') {
                currentData = [...gaugeData];
            } else if (v === 'valid') {
                currentData = gaugeData.filter(d => d.status === 'valid');
            } else {
                currentData = gaugeData.filter(d => d.status === 'invalid');
            }
            renderTable(currentData);
        });
    }

    // ✅ 搜索（基于当前筛选结果再过滤）
    const searchInput = document.getElementById('search');
    if (searchInput) {
        searchInput.addEventListener('input', function() {
            const term = this.value.toLowerCase().trim();
            if (!term) {
                renderTable(currentData);
                return;
            }
            const filtered = currentData.filter(d =>
                d.fileName.toLowerCase().includes(term) ||
                d.instrumentNumber.toLowerCase().includes(term)
            );
            renderTable(filtered);
        });
    }

    // 关闭模态框
    const cb = document.querySelector('.close-btn');
    if (cb) cb.addEventListener('click', () => { document.getElementById('image-modal').style.display='none'; });
    const modal = document.getElementById('image-modal');
    if (modal) modal.addEventListener('click', function(e) { if(e.target===this) this.style.display='none'; });
});
'''

try:
    # 写入带时间戳的备份文件 → backup 文件夹
    write_js_file(backup_file, data)
    print(f"✅ 备份文件已生成: {backup_file}")

    # 写入固定引用文件 → output_dir 根目录
    write_js_file(fixed_output_file, data)
    print(f"✅ 固定引用文件已更新: {fixed_output_file}")

    print(f"📊 数据总条数: {len(data)}")
    valid_count = sum(1 for d in data if d['status']=='valid')
    invalid_count = len(data) - valid_count
    print(f"   ✅ 有效: {valid_count} 条")
    print(f"   ❌ 无效: {invalid_count} 条")

    success_msg = (
        f"螺纹检具数据保存成功！\n\n"
        f"📁 备份文件: {backup_file}\n"
        f"📄 引用文件: {fixed_output_file}\n"
        f"📋 状态文件: {state_file}\n\n"
        f"记录条数: {len(data)} (有效: {valid_count}, 无效: {invalid_count})"
    )
    messagebox.showinfo("保存成功", success_msg)

    try:
        open_file_in_explorer(fixed_output_file)
    except Exception as e:
        print(f"打开文件资源管理器失败: {str(e)}")

except PermissionError:
    error_msg = f"无法保存文件\n请确保文件未被其他程序打开且您有写入权限"
    messagebox.showerror("保存失败", error_msg)
except Exception as e:
    error_msg = f"保存文件时出错: {str(e)}"
    messagebox.showerror("错误", error_msg)
