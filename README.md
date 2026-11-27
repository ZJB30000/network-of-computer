# 局域网聊天室

一个基于 FastAPI、WebSocket 和 SQLite 的小型局域网即时聊天系统。浏览器加载静态前端，FastAPI 提供房间列表与健康状态接口，WebSocket 在房间内实时广播消息和在线成员变化，SQLite 保存聊天记录。

## 软件环境

- Python 3.12 或更高版本
- FastAPI 0.135.2
- Uvicorn 0.42.0
- WebSockets 15.0.1
- SQLite（Python 标准库自带）

当前课程机已安装上述 Python 包，正常运行不需要再次安装。`requirements.txt` 用于在其他电脑复现环境。
在其他电脑准备环境时，可运行 `python -m pip install -r requirements.txt` 安装这些依赖。

## 启动

在本目录运行：

```powershell
python -m uvicorn main:app --host 0.0.0.0 --port 8080
```

本机浏览器打开 `http://127.0.0.1:8080`。首次启动时程序会在项目目录创建 `chat_history.sqlite3`，不需要额外初始化数据库。

## 局域网访问

1. 启动服务的电脑和访问设备连接到同一个局域网。
2. 在服务电脑运行 `ipconfig`，查找当前网络适配器的 IPv4 地址。
3. 在另一台设备的浏览器访问 `http://服务电脑IPv4地址:8080`。
4. 若 Windows 防火墙询问是否允许 Python 在专用网络通信，只允许专用网络访问；不要关闭防火墙。

服务绑定到 `0.0.0.0` 是为了接受局域网连接。本项目没有配置公网域名、云服务器或公网访问。

## 功能

- 综合讨论、课程交流、项目协作和日常闲聊四个房间。
- 昵称加入，在线成员实时更新。
- 房间内通过 WebSocket 实时发送和接收文本消息。
- 按房间保存最近聊天记录，重进房间后加载最近 100 条。
- 支持手机窄屏布局；昵称上限 20 字，消息上限 500 字。

## 自动化验收

在项目目录运行：

```powershell
python -m unittest discover -s tests -v
```

验收用例会启动独立的本机测试服务和临时 SQLite 数据库，检查 HTTP 接口、两个会话的实时消息转发、房间隔离、成员状态、历史记录和输入边界。自动化测试覆盖服务集成行为；另一台实体设备通过局域网 IPv4 访问仍需在目标网络现场确认。

## 目录

```text
main.py                 FastAPI 接口、WebSocket 处理与 SQLite 读写
static/index.html       页面结构
static/styles.css       页面样式与响应式布局
static/app.js           房间连接、消息渲染与交互
requirements.txt        Python 依赖版本
tests/test_acceptance.py HTTP、WebSocket 与数据持久化集成验收
```

## 当前范围

这是课程演示用的局域网项目。昵称用于区分房间内的会话，没有账号注册、密码认证、私聊、文件传输或公网部署功能。它不对消息做端到端加密，适合在可信任的课堂或小组局域网演示。

## WebSocket 消息协议示例

客户端发送：

```json
{"content":"大家好，开始联调"}
```

服务端广播：

```json
{
  "type": "message",
  "item": {
    "room_id": "general",
    "nickname": "Alice",
    "content": "大家好，开始联调",
    "created_at": "2026-11-23T23:00:00+08:00"
  }
}
```

加入房间后先收到 `history`，成员变化使用 `presence`，输入不合法时使用 `error`。客户端只渲染当前 `activeSocket` 的事件，切换房间时先关闭旧连接再建立新连接。

## 常见排障

| 现象 | 检查顺序 |
|---|---|
| 首页打不开 | 确认 Uvicorn 正在运行、端口未被占用，并访问正确的 IPv4 地址。 |
| 页面能开但消息不动 | 检查浏览器是否显示“已连接”，再确认 WebSocket 路径和房间编号未被代理改写。 |
| 同网设备打不开 | 确认两台设备处于可互访网络，Windows 防火墙只允许专用网络通信。 |
| 重启后在线人数为空 | 这是预期行为；在线连接保存在进程内存，历史消息仍保存在 SQLite。 |
| 发送超长消息 | 单条消息上限为 500 个字符，服务端会返回 `error`，不会写入数据库。 |
