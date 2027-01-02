# Codex Model Switch

担心 Codex 换了模型、回答质量下降时，可以先核对每一轮的请求型号。手动打开的对话直接做事。需要分工时，主会话在同一项目里创建普通独立会话，按 **Astra → Sol → Astra** 逐轮问候并核验，通过后才发送原任务。

[查看完整全局规则](templates/AGENTS.md) · [查看独立会话技能](codex-model-switch/SKILL.md) · [只复制署名规则](signature.md)

这套“防降质”方法能发现客户端记录和回复署名之间的差异。请求记录与用量记录可能同源，无法独立证明后端运行的模型。三轮切换对回答质量的改善尚未得到验证。

## 安装或升级

需要 Python 3.10+ 和支持普通会话创建、逐轮指定型号、读取本地会话记录的 Codex 桌面端。两个型号都要在当前账户中可用。安装器只用 Python 标准库。

```sh
git clone https://github.com/uy6i/codex-model-switch.git
cd codex-model-switch
python install.py
```

已有旧版时，在原仓库目录运行以下命令。

```sh
git pull --ff-only
python install.py
```

安装后新开一个手动会话。先发一个普通问题，确认直接得到答案，并在最后一行看到完整型号或「使用模型：无法确认」。

整套安装会写入两处，作用于当前用户的所有项目。

| 内容 | 位置 |
| --- | --- |
| [全局规则](templates/AGENTS.md) | 默认写入 `~/.codex/AGENTS.md`。设置了 `CODEX_HOME` 时使用该目录，优先选用非空的 `AGENTS.override.md`。 |
| [技能与核验脚本](codex-model-switch/) | `~/.agents/skills/codex-model-switch/` |

旧版安装器写入的署名区块会升级为完整规则，未改动的旧技能会同步更新。重复运行不会重复追加。安装器保留标记之外的内容，检测到区块或技能被手动修改时会提示检查。若曾手动粘贴旧规则，请先对照模板合并，避免多套指令冲突。

仅需单项时仍可运行 `python install.py signature` 或 `python install.py skill`。仅安装技能时，按需调用 `$codex-model-switch`。相关文档见 [Codex 指令查找顺序](https://developers.openai.com/codex/guides/agents-md/) 和 [技能安装位置](https://developers.openai.com/codex/skills/)。

## 实际用法

安装完整规则后，主会话遇到需要分工的任务时会使用普通独立会话。即使用户说“开子智能体”，也按同一流程执行。来源不明的对话按手动创建处理。

可以在有 README 的本机项目里试一次。

```text
开一个独立工作会话，只读当前项目的 README，概括三个要点。
请在主会话里给我核验结果和摘要，验收后归档临时会话。
```

主会话保留任务，以下各轮都在**同一个工作会话**里完成。

| 轮次 | 请求型号 | 主会话核对什么 |
| --- | --- | --- |
| 1 | `gpt-6.3-astra` | 创建来源、首轮 ID、问候和署名 |
| 2 | `gpt-6.2-sol` | 会话 ID 相同、轮次 ID 不同，型号已切换 |
| 3 | `gpt-6.3-astra` | 已切回主模型，三轮记录齐全 |
| 执行 | `gpt-6.3-astra` | 发送原任务，收集和验收结果 |

每次问候正文只有「你好」，另起一行署名。工作会话每轮回复后等待主会话，禁止递归创建会话。中断时按原 ID 恢复，从尚未通过的轮次接续。无法核实时暂停原任务，报告进度和下一步所需型号。

验收后自动归档本次创建的临时会话。用户置顶、要求保留、追加过消息，以及运行中、待确认、待返工的会话都会保留。三轮问候会产生模型用量。安装和本地核验不会发起模型请求。

## 自己核对记录

在 Codex 的终端中进入仓库目录。第一条查看当前会话最近的请求型号，第二条检查独立会话。请把占位符替换为实际 ID。

```sh
python codex-model-switch/scripts/check.py
python codex-model-switch/scripts/check.py "<工作会话 UUID>" --parent "<主会话 UUID>"
```

主会话 ID 默认取 `CODEX_THREAD_ID`。脚本只读指定 ID 对应的本机 `sessions` 或 `archived_sessions` 记录。它会比对委派来源、问候标记、`turn_context`、`token_usage_record` 和最终回复。核对自定义型号的历史记录时可追加 `--primary 型号A --alternate 型号B`。

| 输出 | 含义 |
| --- | --- |
| `origin_verified` | 首轮是否包含指定主会话发出的委派标记。手动聊天不补做问候。 |
| `passed` | 已通过的轮次 ID 与型号，按顺序列出。 |
| `next_greeting` | 下一轮问候及目标型号。来源未核实或三轮完成时为空。 |
| `ready` | 三轮都通过才为 `true`。 |

尚未通过时，先检查会话 ID、日志写入进度和是否还有请求在运行。退出码 0 表示核验通过或查到请求型号，1 表示尚未核实，2 表示参数或记录读取出错。

## 卸载与测试

```sh
python install.py --remove
python -m unittest discover -s tests -v
```

卸载只处理安装器管理的区块和技能文件。单独安装的组件可用 `python install.py signature --remove` 或 `python install.py skill --remove` 移除。离线测试使用临时目录和模拟记录。

[MIT 许可证](LICENSE)
