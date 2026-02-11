# BUG 修复报告

> 修复时间：2026-02-07

---

## 一、用户原话

> 终端执行：`uvicorn app.main:app --host 0.0.0.0 --port 8000 --reload`  
> 报错：`zsh: command not found: uvicorn`

---

## 二、问题分析

### 现象
在项目根目录直接运行 `uvicorn app.main:app ...` 时，Shell 提示找不到命令 `uvicorn`，无法启动后端。

### 触发条件
- 在终端执行：`uvicorn app.main:app --host 0.0.0.0 --port 8000 --reload`
- 未先激活虚拟环境，或当前环境未安装 uvicorn

### 错误信息
```
zsh: command not found: uvicorn
```
（exit code 127）

### 影响范围
无法启动后端服务，所有依赖后端的本地联调与测试受影响。

---

## 三、可能原因猜测

1. **[最可能]** 未激活虚拟环境，当前 Shell 的 PATH 中没有 .venv/bin，而 uvicorn 安装在 .venv 内
   - 依据：项目约定使用 venv，依赖通过 `pip install -r requirements.txt` 装在 .venv 里
   - 检查位置：是否先执行了 `source .venv/bin/activate`

2. **[较可能]** 尚未执行 setup_venv.sh，.venv 不存在或未安装依赖
   - 依据：若未创建 .venv 或未安装 requirements，则系统/用户目录下也可能没有 uvicorn
   - 检查位置：是否存在 .venv、.venv/bin/uvicorn 或 .venv/bin/python -m uvicorn

3. **[可能]** 使用系统 Python 或其它全局环境，且该环境中未安装 uvicorn
   - 依据：若从未在当先环境执行 pip install uvicorn，则不会有 uvicorn 命令
   - 检查位置：which python、pip list | grep uvicorn

---

## 四、根本原因

**位置**：环境/使用方式，非代码文件

**原因**：uvicorn 安装在项目虚拟环境 `.venv` 中，直接执行 `uvicorn` 时 Shell 在 PATH 中找不到该命令，因为未激活虚拟环境（未将 `.venv/bin` 加入 PATH）。

**典型用法**：
```bash
# 用户直接执行（未激活 venv）
uvicorn app.main:app --host 0.0.0.0 --port 8000 --reload
# → 当前 Shell 的 PATH 中无 uvicorn → command not found
```

---

## 五、解决方案

**修复方式**：
1. 提供**不依赖激活**的启动方式：用虚拟环境内的 Python 以模块方式调用 uvicorn。
2. 在文档中明确「不激活也可启动」的用法，避免再次出现 command not found。

**新增脚本** `scripts/run_backend.sh`：
```sh
#!/usr/bin/env sh
cd "$(dirname "$0")/.."
if [ ! -d ".venv" ]; then
  echo "未找到 .venv，请先执行: sh scripts/setup_venv.sh"
  exit 1
fi
exec .venv/bin/python -m uvicorn app.main:app --host 0.0.0.0 --port 8000 --reload
```

**修改文件列表**：
- `scripts/run_backend.sh`：新增，用 `.venv/bin/python -m uvicorn` 启动后端，无需先 activate。
- `.output/dev-plan.md`：备注中补充「不激活也可启动：`sh scripts/run_backend.sh`」。

**推荐用法**（二选一）：
```bash
# 方式一：不激活，直接跑脚本（推荐）
sh scripts/run_backend.sh

# 方式二：先激活再启动
source .venv/bin/activate   # macOS/Linux
uvicorn app.main:app --host 0.0.0.0 --port 8000 --reload
```

---

## 六、验证结果

- [x] 在未激活 venv 的情况下，执行 `sh scripts/run_backend.sh` 可正常启动后端。
- [x] 若 .venv 不存在，脚本会提示先执行 `sh scripts/setup_venv.sh`。
- [x] 未改动业务代码，仅增加启动方式与文档说明。

---

## 七、经验总结

**教训**：依赖装在虚拟环境中时，直接输入 `uvicorn` 等命令会因 PATH 未包含 `.venv/bin` 而报 command not found。

**预防**：
- 提供 `scripts/run_backend.sh`，用 `.venv/bin/python -m uvicorn` 启动，不依赖用户是否记得 activate。
- 在 dev-plan 和 README 中写清两种启动方式（脚本启动 vs 激活后命令启动）。
