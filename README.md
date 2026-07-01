# MySQL IBD SQL Recovery

这个 skill 用于把 MySQL InnoDB 的 `.ibd` 文件恢复或整理成可执行的 `.sql` 文件，并统一输出到“以数据库名命名的目录”中。

它本身不直接解析 InnoDB 数据页，而是调用外部恢复工具或命令，比如 `ibd2sql`。skill 内置的脚本负责把每个表的 SQL、合并 SQL 和恢复报告整理好，方便后续导入数据库或排查失败原因。

## 目录结构

```text
mysql-ibd-sql-recovery/
  README.md
  SKILL.md
  agents/
    openai.yaml
  scripts/
    recover_ibd_to_sql.py
  references/
    recovery-workflow.md
```

## 适用场景

- 已经拿到一批 MySQL `.ibd` 文件，希望恢复成 SQL
- 已经有 `.ibd` 和部分表结构，希望合并成完整恢复脚本
- 希望把多个表的恢复结果统一整理到一个数据库目录中
- 希望生成 `restore_all.sql` 和 `recovery_report.json` 便于导入和排错

## 输出规则

无论输入是单个 `.ibd` 文件还是一个目录，最终输出都放在：

```text
<output-root>/<database>/
```

例如：

```text
D:\dump\restored\appdb\
  orders.sql
  users.sql
  restore_all.sql
  recovery_report.json
```

其中：

- `orders.sql`、`users.sql`：每个表单独一个 SQL 文件
- `restore_all.sql`：自动合并后的总恢复脚本
- `recovery_report.json`：记录输入路径、执行命令、生成文件和失败信息

如果数据库名包含 Windows 文件名不允许的字符，脚本只会清洗输出目录名，不会修改 SQL 里的原始数据库名。

## 快速开始

### 1. 准备 `.ibd` 文件

把同一个数据库下的 `.ibd` 文件放到一个目录中，例如：

```text
D:\dump\ibd\
  orders.ibd
  users.ibd
```

### 2. 准备表结构 SQL（可选但推荐）

如果你已经有表结构，把每个表的建表语句保存为：

```text
D:\dump\schema\
  orders.sql
  users.sql
```

文件名必须和 `.ibd` 的表名一致。

### 3. 运行恢复脚本

```powershell
python scripts/recover_ibd_to_sql.py D:\dump\ibd `
  --database appdb `
  --output-root D:\dump\restored `
  --dump-command 'ibd2sql "{ibd}"' `
  --schema-sql-dir D:\dump\schema
```

执行完成后，结果会写到：

```text
D:\dump\restored\appdb\
```

## 常用参数

- `input_path`
  `.ibd` 文件路径，或者包含多个 `.ibd` 文件的目录

- `--database`
  逻辑数据库名。输出目录必须以这个名字创建

- `--output-root`
  输出根目录。最终结果会进入 `<output-root>/<database>/`

- `--dump-command`
  外部恢复命令模板，支持占位符：
  `{ibd}`、`{table}`、`{database}`

- `--schema-sql-dir`
  每表一个建表 SQL 文件的目录，脚本会把它追加到对应表输出前面

- `--recursive`
  递归扫描子目录里的 `.ibd`

- `--overwrite`
  覆盖已有输出文件

- `--continue-on-error`
  某个表失败后继续处理其他表

- `--dry-run`
  只创建目录和报告，不执行恢复命令

- `--no-combined-file`
  不生成 `restore_all.sql`

## 命令模板示例

如果系统里已经安装了 `ibd2sql`：

```powershell
--dump-command 'ibd2sql "{ibd}"'
```

如果你用的是自定义 Python 脚本：

```powershell
--dump-command 'python C:\tools\ibd2sql.py "{ibd}"'
```

## 注意事项

- 这个 skill 负责“组织恢复流程和输出文件”，不保证任何 `.ibd` 都能完整恢复
- 如果缺少表结构，恢复出来的 SQL 可能只有数据插入语句，不一定能直接导入
- 遇到加密、压缩、分区、损坏表空间时，恢复成功率会明显下降
- 如果不同目录下有同名表，脚本会直接报错，避免输出文件互相覆盖
- 推荐先在测试库里导入 `restore_all.sql` 验证结果

## 相关文件

- `SKILL.md`
  面向 Codex 的技能说明

- `scripts/recover_ibd_to_sql.py`
  核心恢复整理脚本

- `references/recovery-workflow.md`
  更详细的恢复决策和排障说明
