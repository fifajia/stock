# lagun — MySQL Web 管理客户端（本地开发工具）

开源项目 [anudeepd/lagun](https://github.com/anudeepd/lagun)（MIT），Web 版
MySQL/MariaDB GUI 编辑器。**与项目技术栈统一**：后端 FastAPI + 前端 React，
数据驱动 PyMySQL / aiomysql。

## 启动

方式一（推荐，双击即可）：

```
tools/lagun/start_lagun.bat
```

方式二（命令行，可带参数）：

```bash
# 用项目隔离 Python 环境
C:\Users\YUNAN\.workbuddy\binaries\python\envs\default\Scripts\python.exe tools\lagun\run_lagun.py
# 等价参数：--no-open 不自动开浏览器 / --port 9090 换端口
```

启动后浏览器访问 http://127.0.0.1:8080

## 连接本机 MySQL

打开页面后在连接表单填入：

| 项 | 值 |
|---|---|
| Server / Host | 127.0.0.1 |
| Port | 3306 |
| User | root |
| Password | （空） |
| Database | stock |

## Windows 兼容性说明

lagun 的 LDAP 管理模块无条件 `import fcntl`（Unix 专属文件锁模块），Windows 上
直接启动会崩溃。`run_lagun.py` 启动器在导入前注入安全的 fcntl stub 绕过——
LDAP 功能不启用，不影响任何正常功能。

## 常用功能

- SQL 编辑器：语法高亮、自动补全、多标签、多语句一次执行
- Schema 浏览器：库 / 表 / 列 / 索引
- 表数据内联编辑：改单元格、插入行、删除行
- 导入导出：CSV / SQL（大文件流式）
- 查询历史、书签、连接配置管理

## 版本管理

当前安装：lagun 0.1.85（2026-08-25 发布，活跃迭代中）。升级：

```bash
C:\Users\YUNAN\.workbuddy\binaries\python\envs\default\Scripts\python.exe -m pip install -U lagun
```
