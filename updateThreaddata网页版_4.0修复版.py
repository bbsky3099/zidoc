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
    {'folder': '非公制内螺纹牙规清单表', 'type': '非公制内螺纹牙规', 'prefix': 'TSH_MZ_TG'},
    {'folder': '非公制外螺纹环规清单表', 'type': '非公制外螺纹环规', 'prefix': 'TSH_MZ_TR'},
    {'folder': '公制内螺纹牙规清单表',   'type': '公制内螺纹牙规',   'prefix': 'TSH_GZ_TG'},
    {'folder': '公制外螺纹环规清单表',   'type': '公制外螺纹环规',   'prefix': 'TSH_GZ_TR'},
]

print(f"目标文件夹路径: {root_dir}")
print(f"输出文件夹路径: {output_dir}")
print(f"备份文件夹路径: {backup_dir}")
print(f"状态文件路径: {state_file}")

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
    name = os.path.splitext(file_name)[0]
    # 中文引号 → 斜杠
    name = name.replace('\u201c', '/')  # " 左双引号
    name = name.replace('\u201d', '/')  # " 右双引号
    name = name.replace('\u2018', '/')  # ' 左单引号
    name = name.replace('\u2019', '/')  # ' 右单引号
    # 中文全角括号 → 半角括号
    name = name.replace('（', '(').replace('）', ')')
    # 连续斜杠合并为单个
    while '//' in name:
        name = name.replace('//', '/')
    # 多余空格
    name = name.replace('  ', ' ').strip()
    # 去除首尾多余的斜杠
    name = name.strip('/').strip()
    # 去除副本标记
    for n in range(1, 6):
        name = name.replace(f'({n})', '').replace(f'（{n}）', '')
    return name.strip()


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


# ==================== 核心逻辑 ====================

# 加载上一次的状态
state = load_state(state_file)

# 确保状态结构完整
for cfg in folders_config:
    folder = cfg['folder']
    if folder not in state:
        state[folder] = {'next_counter': 1, 'entries': {}}

# 确保输出目录存在
if not os.path.exists(output_dir):
    try:
        os.makedirs(output_dir)
        print(f"✅ 创建输出目录: {output_dir}")
    except Exception as e:
        print(f"❌ 创建输出目录失败: {str(e)}")
        messagebox.showerror("错误", f"创建输出目录失败: {str(e)}")

# 确保备份目录存在
if not os.path.exists(backup_dir):
    try:
        os.makedirs(backup_dir)
        print(f"📁 创建备份文件夹: {backup_dir}")
    except Exception as e:
        print(f"❌ 创建备份文件夹失败: {str(e)}")
else:
    print(f"📁 备份文件夹已存在: {backup_dir}")

# 扫描当前文件夹，收集实际存在的文件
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
                    clean_name = clean_file_name(file)
                    rel_path = os.path.relpath(abs_path, output_dir).replace(os.sep, '/')
                    file_hash = get_file_hash(abs_path)
                    file_list.append({
                        'clean_name': clean_name,
                        'abs_path': abs_path,
                        'rel_path': rel_path,
                        'hash': file_hash
                    })
    current_files[folder] = file_list

# 对公制类型的文件夹排序
for cfg in folders_config:
    folder = cfg['folder']
    if '公制' in cfg['type']:
        current_files[folder].sort(key=lambda x: extract_m_number(x['clean_name']))

# 构建当前数据列表，同时更新状态
data = []
changes_made = []

for cfg in folders_config:
    folder = cfg['folder']
    item_type = cfg['type']
    prefix = cfg['prefix']
    folder_state = state[folder]
    entries = folder_state['entries']

    current_names = set()
    for f_info in current_files[folder]:
        clean_name = f_info['clean_name']
        current_names.add(clean_name)

        if clean_name in entries:
            old_hash = entries[clean_name].get('file_hash', '')
            if f_info['hash'] != old_hash:
                entries[clean_name]['file_hash'] = f_info['hash']
                entries[clean_name]['rel_path'] = f_info['rel_path']
                changes_made.append(f"📝 更新: [{item_type}] {clean_name} (编号不变: {entries[clean_name]['counter']:03d})")
        else:
            new_counter = folder_state['next_counter']
            entries[clean_name] = {
                'counter': new_counter,
                'rel_path': f_info['rel_path'],
                'file_hash': f_info['hash']
            }
            folder_state['next_counter'] = new_counter + 1
            changes_made.append(f"✅ 新增: [{item_type}] {clean_name} → 编号 {new_counter:03d}")

    deleted_names = set(entries.keys()) - current_names
    for del_name in deleted_names:
        counter_val = entries[del_name]['counter']
        changes_made.append(f"❌ 删除: [{item_type}] {del_name} → 编号 {counter_val:03d} 标记为无效")

    for f_info in current_files[folder]:
        clean_name = f_info['clean_name']
        counter_val = entries[clean_name]['counter']
        tool_id = f"{prefix}-【{clean_name}】-{counter_val:03d}"
        data.append({
            'type': item_type,
            'fileName': clean_name,
            'instrumentNumber': tool_id,
            'imagePath': f_info['rel_path'],
            'status': 'valid'
        })

    for del_name in sorted(deleted_names):
        del_entry = entries[del_name]
        counter_val = del_entry['counter']
        old_rel_path = del_entry.get('rel_path', '')
        tool_id = f"{prefix}-【{del_name}】-{counter_val:03d}"
        data.append({
            'type': item_type,
            'fileName': del_name,
            'instrumentNumber': tool_id,
            'imagePath': old_rel_path,
            'status': 'invalid'
        })

# 打印变更日志
if changes_made:
    print(f"\n========== 本次变更记录（共 {len(changes_made)} 条）==========")
    for change in changes_made:
        print(change)
    print("==========================================\n")
else:
    print("\n✨ 未检测到任何变更，文件列表与上次一致\n")

# 保存更新后的状态
save_state(state_file, state)
print(f"✅ 状态文件已保存: {state_file}")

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
            line = (
                f'{{ type: "{item["type"]}", '
                f'fileName: "{item["fileName"]}", '
                f'instrumentNumber: "{item["instrumentNumber"]}", '
                f'imagePath: "{item["imagePath"]}", '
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
