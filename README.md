# MediaScout Search（海鸥版）

给 39.106.169.21:6161 做的独立搜索前端：输入关键词 → 调 `/api/user/resources/1?q=关键词` → 展示资源链接。

## 跑起来

```bash
cd /vol1/1000/docker/mediascout-search
docker compose up -d --build
```

访问：http://192.168.10.14:6162/

## 结构

- `app.py` — Flask 后端：登录 `/api/user/login` 拿 `user_token` cookie 并落盘 `/app/data/token.json`，
  之后所有请求带 `X-User-Token` 头；401 自动重登一次。
- `templates/index.html` — 搜索页：搜索框 / 类型筛选（全部 115 ED2K）/ 排序（体积、时间）/ 复制链接。
- `docker-compose.yml` — 用 `network_mode: host`（NAS 的 bridge 地址池已经满了，建不了新网桥）。
- `data/token.json` — 运行期自动生成的会话 token（容器内 600 权限）。

## 接口

| 路径 | 说明 |
|---|---|
| `GET /` | 搜索页 |
| `GET /api/search?q=关键词` | 透传上游 `/api/user/resources/1?q=关键词`，返回 `{ok,count,unlocked,cost,data[]}` |
| `GET /api/status` | 当前账号 / 积分 / token 状态 |
| `POST /api/relogin` | 手动重新登录 |
| `GET /api/health` | 健康检查 |

## 环境变量

| 名称 | 默认 | 说明 |
|---|---|---|
| `UPSTREAM_BASE` | `http://39.106.169.21:6161` | 上游站点 |
| `ACCOUNT_USER` | `xiaoxu` | 登录账号 |
| `ACCOUNT_PASS` | `bws3b7eh` | 登录密码 |
| `TOKEN_FILE` | `/app/data/token.json` | token 落盘位置 |
| `PORT` | `8000`（compose 里设 6162） | 监听端口 |
| `CACHE_TTL` | `30` | 同关键词结果缓存秒数 |
