# Codex Model Switch

当你觉得 GPT 突然“降智”，先看看这轮到底请求了哪个模型。这个项目提供两种可以单独使用的功能：

- **回复署名**：要求每次最终回复末尾写出模型名称。无法确认时明确写「使用模型：无法确认」。
- **三轮切换**：让 Codex 主会话在同一个独立工作会话里依次请求 A → B → A。每轮只说「你好」并署名，核对通过后才交付实际任务。

起因是一次手机端使用经历。界面选中了 6.3 Astra，首条回复却只署了 GPT-6。后来对照记录，发现有时首轮请求确实用了另一个型号，有时只是署名不完整。

**核验范围**是客户端请求记录、用量记录中的型号字段和实际回复。它们可能同源，无法独立证明后端实际运行的模型。三轮切换是一种可复现的排查方法，尚无证据表明它能提高回答质量或解除服务限制。

## 只想让 ChatGPT 每次署名

打开 ChatGPT 的「设置 → 个性化 → 自定义指令」，在现有指令后补充以下文字即可。也可以复制 [signature.md](signature.md)。[自定义指令说明](https://help.openai.com/en/articles/8096356-chatgpt-custom-instructions)

```text
每次最终回复末尾单独一行写「使用模型：<完整模型名称>」。
请以当前轮次能够确认的完整型号为准。只有系列名或无法确认时，写「使用模型：无法确认」。
禁止根据我的要求、之前的回复或回答风格猜测型号。
若我要求严格的 JSON 等格式，请优先遵守输出格式。
```

普通聊天中的这段文字只约束回答格式。手动切换时，请在同一个对话中用模型选择器依次选 A、B、A，每次发送「请只回复你好并署名」，等上一轮完成后再切换。

## 在 Codex 安装

需要 Python 3.10 或更高版本，只用标准库。自动切换还需要 Codex 桌面端支持创建普通会话、逐轮指定模型、读取会话和本地 JSONL 记录。下方使用 `python`，也可按环境替换为 `python3` 或 `py -3`。

```sh
git clone https://github.com/uy6i/codex-model-switch.git
cd codex-model-switch
python install.py signature
python install.py skill
```

| 命令 | 作用 |
| --- | --- |
| `python install.py signature` | 在当前 Codex 全局指令文件末尾加入带标记的署名区块 |
| `python install.py skill` | 将技能装到 `~/.agents/skills/codex-model-switch` |

可以只运行其中一条。全局指令默认位于 `~/.codex/AGENTS.md`，设置了 `CODEX_HOME` 时使用该目录。已有非空的 `AGENTS.override.md` 时优先写入它。已有同类署名规则时，建议直接用技能。安装后新开会话加载规则。[Codex 指令查找顺序](https://developers.openai.com/codex/guides/agents-md/) · [技能安装位置](https://developers.openai.com/codex/skills/)

## 运行一次三轮切换

在 Codex 桌面端打开本机项目，把下面的请求发送给主会话：

```text
使用 $codex-model-switch，创建一个独立工作会话，逐轮发送三次问候。
主模型 gpt-6.3-astra，备用模型 gpt-6.2-sol。
核验全部通过后，继续在同一工作会话中概括当前项目 README 的前三个要点。
只读文件，完成后向我汇报并归档该工作会话。
```

两个型号都要在你的账户上可用。可以在请求中替换为其他两个完整模型 ID。技能按需触发，已有的普通聊天可以直接作为主会话。每次问候都会产生模型用量，输入还包括工具说明、上下文及历史。安装和只读核验本身不会请求模型。

| 轮次 | 工作会话 | 主会话检查 |
| --- | --- | --- |
| 1 | 主模型回复「你好」并署名 | 记录工作会话 ID 和首轮 ID |
| 2 | 备用模型回复「你好」并署名 | 同一会话，新的轮次 ID，型号已切换 |
| 3 | 主模型回复「你好」并署名 | 三轮顺序及署名均匹配 |
| 4 | 主模型执行实际任务 | 收集结果，验收后归档临时会话 |

主会话通过桌面工具发起每轮，Python 脚本负责本地核对。工作会话不会再开子会话。原生子智能体在部分版本中拒绝直接指定下一轮模型，因此这里选择普通独立会话。置顶、用户追加过消息或待返工的会话保留在侧栏。[技能流程](codex-model-switch/SKILL.md)

## 自己查记录

在 Codex 启动的终端、仓库根目录运行。第一条打印当前会话最近的请求型号。第二条核对技能创建的工作会话，将占位符换成实际 ID。

```sh
python codex-model-switch/scripts/check.py
python codex-model-switch/scripts/check.py "<工作会话 UUID>" --parent "<主会话 UUID>"
```

主会话 ID 默认取环境变量 `CODEX_THREAD_ID`。使用其他型号时追加 `--primary 型号A --alternate 型号B`。脚本只读取目标 ID 对应的 `sessions` 或 `archived_sessions` 记录。它核对委派来源、三次问候标记、各轮 `turn_context` 和 `token_usage_record` 中的型号以及最终署名。

- `ready=true` 表示已找到三个符合条件的独立轮次。手动聊天没有技能的委派标记，不适用这一检查。
- `ready=false` 时先看 `passed` 和最新轮次。等待写盘后再核对，避免重复发消息。
- 查不到记录时，检查 `CODEX_HOME`、会话 ID 和客户端版本。本地日志结构可能随版本变化。请勿上传真实会话日志、凭据或私人项目内容。

## 卸载与测试

```sh
python install.py skill --remove
python install.py signature --remove
python -m unittest discover -s tests -v
```

卸载只处理安装器管理的文件和标记区块。如果发现用户改过相关内容，安装器会停下供人工检查。单元测试使用临时目录和模拟会话，可离线运行。

## 许可

[MIT](LICENSE)
