# RolePulse：自己的域名 + 阿里云 ECS 从零部署

更新：2026-11-13。适用项目：`RuixinZhao/jobgraph-kg`。核对基线：`6b828cf5a51ccd14ee79c5be44a2d06dbf42c063`。

## 先看结论，再花钱

你的截图是 **99 元 ECS，青岛，2 核 / 2GB，40GiB 系统盘，固定 3Mbps 带宽**，不是轻量应用服务器。截图没有显示购买时长和续费条件，下单前还要确认是否一年、续费金额、是否包含公网 IPv4 和带宽费用。

**不要直接照搬本地全套服务到这台机器后就公开上线。** 当前系统包含前端、Python 后端、PostgreSQL、Neo4j、OCR、Chromium 和 LibreOffice；2GB 是资源受限的试运行环境。本文先给出完整软件栈的安装路径，再给出 2GB 的降级试运行路径。降级不代表所有功能完整可用。

按项目依赖估计，4GB 内存更适合低并发完整试运行，8GB 留出的余量更多；这不是压力测试结论。2GB 可以先试，是否保留取决于第 12 节的验收结果。Swap 只能防止短时内存不足，不能代替物理内存。

截图中的“**云·原生建站—容器版 / 云市场**”不是本文使用的系统。新购时选择 **公共镜像 → Ubuntu → 24.04 LTS → x86_64**。不要选 WordPress、第三方建站面板或 ARM 镜像。若已经购买且有数据，先备份，再考虑更换系统；重装会清空系统盘。

阿里云官方活动页当前显示“99 计划”，但账号资格、具体规格和续费应以订单为准：[活动页](https://www.aliyun.com/benefit/select/cloud-discount)。本教程不代购。

> 本次隔离验证发现：`/api/v1/jobs` 连续两次超过 45 秒未返回。请先阅读配套核查报告；本文是操作教程，不是当前版本已满足公开上线条件的承诺。

## 1. 你将搭建什么

```text
浏览器 https://你的域名
        ↓ 443
服务器上的 Nginx（HTTPS 证书）
        ↓ 127.0.0.1:5173
Docker 前端 Nginx（Vue 静态页面 + /api 转发）
        ↓ backend:5172
Python 后端 → PostgreSQL / 图谱文件 / Neo4j（完整模式）
        ↓ 用户主动使用相应 AI 功能时
星火 / 简历模型 API（另行开通、另行计费）
```

域名相当于门牌，ECS 相当于电脑，DNS 把门牌指向电脑的公网 IP，HTTPS 给访问加密。GitHub 保存代码；数据库、上传简历和密钥不等于代码，搬家时要分别处理。

## 2. 准备清单与实际费用

| 项目 | 如何准备 | 费用边界 |
|---|---|---|
| ECS | 按截图选购，操作系统改为公共 Ubuntu | 截图为 99 元，时长和续费需确认 |
| 域名 | 注册一个自己拥有的域名，或使用已有域名的子域名 | 注册、续费单独计价 |
| HTTPS 证书 | 阿里云数字证书管理中申请适用证书，下载 Nginx 格式 | 是否有免费额度及期限以控制台为准 |
| 模型 API | 星火，以及可选的简历模型 | 不包含在服务器价格中；密钥不填不等于全部 AI 功能可用 |
| 备份 | 至少保留一份不在该服务器上的备份 | 快照、云存储可能额外收费 |
| Git LFS | 下载仓库的数据快照 | GitHub 配额/带宽政策可能限制下载 |

3Mbps 的理论传输上限约 0.375MB/s，实际会更低。大图谱页面、简历上传和多人访问都可能受影响。40GiB 要容纳系统、Docker 镜像、构建缓存、数据库、解压数据和备份，不能按源码大小估算空间。

## 3. 域名和备案：先准备，后公开

青岛属于中国内地地域。网站公开提供服务前须完成相应备案流程。域名实名认证、备案主体、服务器资格和材料以阿里云备案系统审核为准，不要假定个人备案必然适用于招聘/HR 类业务；按网站实际功能如实申报。

在阿里云控制台搜索“ICP备案”，按指引填写域名、负责人、网站用途并完成审核。备案期间可以通过 SSH 隧道在自己的电脑上验证，不提前开放网站给公众。备案通过后按要求展示备案信息，并查看控制台提示的后续要求。

官方参考：[备案服务器与接入条件](https://help.aliyun.com/zh/icp-filing/basic-icp-service/user-guide/icp-filing-server-access-information-check)。

## 4. 连接服务器，配置安全组

在 ECS 控制台打开实例，记录“公网 IP”。安全组先只开放 TCP 22，来源设为你自己的公网 IP `/32`。网站正式开放时再允许 TCP 80、443。**不要开放 5172、5173、5432、7474、7687 到公网。**

在 Mac“终端”执行（不是项目编辑器里的代码文件）：

```bash
ssh root@服务器公网IP
```

若镜像的默认用户是 `ubuntu`，使用 `ssh ubuntu@服务器公网IP`，登录后执行 `sudo -i`。也可使用 ECS 控制台“远程连接”。以下服务器命令按 root 用户编写，且只适用于新建的专用 Ubuntu 服务器。

```bash
cat /etc/os-release
uname -m
free -h
df -h /
```

确认 Ubuntu 24.04、`x86_64`。别在本地 Mac 上执行后面的 `apt` 命令。

## 5. 安装 Docker、Git LFS 和 Nginx

这些命令由你执行时会联网下载安装包。若下载超时，先检查网络；不要将不明镜像地址或一键脚本粘贴进服务器。

```bash
apt-get update
apt-get install -y ca-certificates curl git git-lfs python3 openssl nginx
install -m 0755 -d /etc/apt/keyrings
curl -fsSL https://download.docker.com/linux/ubuntu/gpg -o /etc/apt/keyrings/docker.asc
chmod a+r /etc/apt/keyrings/docker.asc
cat > /etc/apt/sources.list.d/docker.sources <<'DOCKER_REPO'
Types: deb
URIs: https://download.docker.com/linux/ubuntu
Suites: noble
Components: stable
Architectures: amd64
Signed-By: /etc/apt/keyrings/docker.asc
DOCKER_REPO
apt-get update
apt-get install -y docker-ce docker-ce-cli containerd.io docker-buildx-plugin docker-compose-plugin
systemctl enable --now docker nginx
docker --version
docker compose version
git lfs version
```

上述步骤适用于全新系统；如果已有 Docker，先查看安装来源，不要直接覆盖。安装依据：[Docker 官方 Ubuntu 安装文档](https://docs.docker.com/engine/install/ubuntu/)。

**仅 2GB 的机器，增加 4GB Swap：**先执行 `swapon --show`。若没有 Swap 且磁盘空间足够，再运行一次：

```bash
fallocate -l 4G /swapfile
chmod 600 /swapfile
mkswap /swapfile
swapon /swapfile
printf '/swapfile none swap sw 0 0\n' >> /etc/fstab
free -h
```

若 `/swapfile` 已存在，停止，不覆盖。建议构建前根分区至少留 15GB 可用空间，这是余量建议，不是精确容量需求。

## 6. 获取真正完整的项目

先在项目维护阶段确认想部署的是 GitHub main，还是本地尚未提交的新功能。当前 GitHub main **不包含本次核查时的 28 项本地改动**；本地新功能未经整理发布前，本教程部署的是远端版本。

在服务器运行：

```bash
mkdir -p /opt
cd /opt
git lfs install
GIT_LFS_SKIP_SMUDGE=1 git clone --depth 1 https://github.com/RuixinZhao/jobgraph-kg.git rolepulse
cd /opt/rolepulse
git lfs pull
git rev-parse HEAD
git lfs fsck
```

若仓库需要认证，使用只读部署密钥或 GitHub 支持的安全认证方式，不把 Token 写进命令 URL、截图或教程。GitHub 下载的普通 ZIP 可能只有 LFS 指针，不能代替此步骤。

核实数据不是几百字节的指针：

```bash
python3 - <<'PY'
from pathlib import Path
from zipfile import is_zipfile
p = Path('quickstart/data/postgres-jobgraph-kg.dump')
with p.open('rb') as f:
    assert f.read(5) == b'PGDMP', '数据库文件缺失或仍是 LFS 指针'
assert is_zipfile('Storage/snapshot/Data.zip'), 'Data.zip 不是真实压缩包'
print('数据文件格式检查通过')
PY
```

本次基线的数据库 dump 约 211MiB，Data.zip 约 446MiB。`Storage/snapshot/database.dump` 与 quickstart dump 内容相同；不要误认为需要恢复两次。今后文件大小可能变化，以 LFS 校验为准。

## 7. 配置自己的密码和域名

统一使用根目录 `docker-compose.yml`，不要混用 `quickstart/docker-compose.quickstart.yml` 的演示密码与 55xxx 端口。

```bash
cd /opt/rolepulse
cp .env.example .env
chmod 600 .env
nano .env
```

`nano` 中编辑后按 Ctrl+O、回车保存，Ctrl+X 退出。必须替换：

| 配置项 | 怎么填 |
|---|---|
| `POSTGRES_PASSWORD` | 独立随机密码，建议 `openssl rand -hex 24` 的结果 |
| `NEO4J_PASSWORD` | 另一个独立随机密码，即使低配不开 Neo4j 也要填以通过 Compose 校验 |
| `AUTH_LOOKUP_SECRET` | `openssl rand -hex 32` 的结果；正式用户建立后不要随便更换 |
| 三个 `AUTH_*_PASSWORD` | 三个不同的新密码，建议随机十六进制至少 24 位 |
| 三个 `AUTH_*_ACCOUNT` | 自己管理的账号；保留默认邮箱也必须改密码 |
| `BACKEND_CORS_ORIGINS` | 最终设为 `https://你的域名`，多个地址用逗号分隔 |
| `AUTH_COOKIE_SECURE` | 隧道 HTTP 测试时 `false`，公开 HTTPS 前改 `true` |
| `FRONTEND_BIND_ADDRESS` | 新增一行，值为 `127.0.0.1` |
| `FRONTEND_PORT` / `BACKEND_PORT` | 保持 `5173` / `5172` |

用纯十六进制数据库密码可避免拼接连接串时出现 `@`、`:` 等 URL 转义问题。Docker 服务使用 Compose 拼接的连接串；`.env.example` 中的宿主机 `BACKEND_DATABASE_URL` 不是容器连接 postgres 的依据。

不要把 `.env` 提交到 GitHub。不要运行并分享完整的 `docker compose config`，它会打印密钥；语法验证只用 `docker compose config --quiet`。

AI 功能需要另外配置 `SPARK_API_PASSWORD` 等，简历模型需要 `BACKEND_RESUME_LLM_*`。首次验收先留空，关闭语义增强；之后确定服务商、用途、发送内容和费用再启用。网站本身并不自动实现本次聊天的“外部调用须同意”规则，面向真实用户时需另行实现和验收同意流程。

数据库快照不自动等于“可公开的数据”：上线前检查账号、简历、原始证据的授权。更换 `AUTH_LOOKUP_SECRET` 会影响账号查找，不能当作已有用户数据库的无损改密方式；演示快照和正式用户迁移要分开处理。

## 8. 构建并启动：完整模式 / 2GB 试运行二选一

### 8A. 完整模式（更适合升级内存后使用）

```bash
cd /opt/rolepulse
docker compose config --quiet
docker compose build backend
docker compose build frontend
docker compose up -d
```

首次构建会下载 Python、Node、OCR 等依赖以及 Chromium/LibreOffice，可能较久。分开构建避免并行构建同时占用内存。下载包失败与内存不足是两类问题，看日志再处理。

根 Compose 没有 quickstart 的独立 `graph-loader` 服务。如需要把 PostgreSQL 的已有图数据镜像到 Neo4j，等 Neo4j 健康后运行：

```bash
docker compose run --rm --no-deps \
  -v "$PWD/quickstart/scripts:/bootstrap:ro" \
  backend python /bootstrap/sync_postgres_to_neo4j.py
```

此命令仅同步 PG 已有图数据，不会自动生成新图谱或调用模型。

### 8B. 你的 2GB 机器：先做降级试运行

在 `.env` 中修改或新增以下值（同一个变量只保留一行）：

```dotenv
KNOWLEDGE_GRAPH_SYNC_NEO4J=false
KNOWLEDGE_GRAPH_SYNC_CONCURRENCY=1
BACKEND_ENABLE_OCR=false
BACKEND_RESUME_LAYOUT_NORMALIZE=false
BACKEND_RESUME_SEMANTIC_ENRICHMENT=false
```

```bash
cd /opt/rolepulse
docker compose config --quiet
docker compose build backend
docker compose build frontend
docker compose up -d postgres backend-migrate data-archives backend frontend
```

这里明确不启动 Neo4j。现有图谱文件的展示路径与 Neo4j 镜像分离，但直接使用 Neo4j 的接口仍可能不可用；**全功能验收不能用这个模式代替**。扫描件 OCR 被关闭，文本 PDF/DOCX 仍需实测；LibreOffice 和浏览器相关任务也可能占用较大内存，先一次一个任务，不运行批量抓取、全量图谱更新和批量模型分析。

注意：以后执行无服务名的 `docker compose up -d` 会启动包括 Neo4j 在内的全部服务，低配模式始终使用上面列明服务的命令。关闭 OCR 不会减小已包含相关依赖的 Docker 镜像体积。

如果构建被 `Killed` 或提示退出 137：查看 `free -h` 和内核 OOM 记录。不要无限重试。升级内存，或在可信 Linux amd64 构建机上制作同提交镜像再传入。Mac Apple Silicon 的默认 arm64 镜像不能直接当作该 ECS 的 amd64 镜像使用。

## 9. 先在自己的电脑验收，不急着开放公网

服务器上：

```bash
docker compose ps -a
docker compose logs --tail=80 postgres backend-migrate data-archives backend
curl -fsS http://127.0.0.1:5172/api/v1/health
curl -I http://127.0.0.1:5173/
```

`backend-migrate` 和 `data-archives` 正常结果是 `Exited (0)`；postgres/backend/frontend 应处于运行状态，健康检查正常。`Exited (1)` 等非零才是失败。

Mac 另开一个终端，保持此窗口不关闭：

```bash
ssh -N -L 5173:127.0.0.1:5173 root@服务器公网IP
```

浏览器打开 `http://localhost:5173`。如果本地 5173 已被开发服务占用，把上面第一个 5173 改为 15173，浏览器打开 `http://localhost:15173`。隧道阶段 CORS 中加入对应 localhost 地址，HTTPS 上线后移除。

登录你刚设置的账号，逐项验证：首页统计、岗位列表、岗位详情、图谱、文本简历解析、匹配、刷新页面后仍登录。AI 学习路径等在没有密钥时不算已验证。现有 `verify_quickstart.sh` 默认走 55xxx 端口且不登录，不能单独作为当前生产验收依据。

## 10. 域名解析和 HTTPS

备案及数据检查完成后，在域名 DNS 控制台添加：记录类型 **A**，主机记录 `@`（根域名）或 `app`（例如 app.example.com），记录值为 ECS 公网 IPv4。已有域名有其他网站时，优先新建子域名，不覆盖原记录。没有配置 IPv6 时不要随意添加 AAAA 记录。

阿里云数字证书管理：申请覆盖这个**完整域名**的证书，按提示做 DNS 验证，签发后选择 Nginx 下载。证书有效期与续签流程以控制台为准，设置到期提醒。

把 Nginx 格式的证书链 PEM 和私钥 KEY 从 Mac 上传到服务器。下面先把占位路径替换为你下载到的文件路径：

```bash
scp /本地路径/证书.pem root@服务器公网IP:/root/rolepulse.pem
scp /本地路径/私钥.key root@服务器公网IP:/root/rolepulse.key
```

服务器执行：

```bash
install -d -m 700 /etc/nginx/ssl/rolepulse
install -m 644 /root/rolepulse.pem /etc/nginx/ssl/rolepulse/fullchain.pem
install -m 600 /root/rolepulse.key /etc/nginx/ssl/rolepulse/privkey.key
nano /etc/nginx/sites-available/rolepulse
```

写入以下内容，把两处 `app.example.com` 替换成真实域名：

```nginx
server {
    listen 80;
    server_name app.example.com;
    return 301 https://$host$request_uri;
}
server {
    listen 443 ssl;
    server_name app.example.com;
    ssl_certificate /etc/nginx/ssl/rolepulse/fullchain.pem;
    ssl_certificate_key /etc/nginx/ssl/rolepulse/privkey.key;
    ssl_protocols TLSv1.2 TLSv1.3;
    client_max_body_size 20m;
    gzip on;
    gzip_types text/css application/javascript application/json image/svg+xml;
    location / {
        proxy_pass http://127.0.0.1:5173;
        proxy_http_version 1.1;
        proxy_set_header Host $host;
        proxy_set_header X-Real-IP $remote_addr;
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto $scheme;
        proxy_read_timeout 300s;
        proxy_send_timeout 300s;
        proxy_buffering off;
    }
}
```

```bash
ln -s /etc/nginx/sites-available/rolepulse /etc/nginx/sites-enabled/rolepulse
nginx -t
systemctl reload nginx
```

若软链接已存在无需重复创建。仅在 `nginx -t` 成功时 reload。根 Compose 的内层 Nginx 会把转发协议设为它收到的 HTTP；若业务依赖真实 HTTPS 协议生成链接，需另外修正代理头传递并验证。当前登录安全 Cookie 由环境变量显式控制。

修改 `/opt/rolepulse/.env`：`AUTH_COOKIE_SECURE=true`，`BACKEND_CORS_ORIGINS=https://你的域名`，然后执行：

```bash
cd /opt/rolepulse
docker compose up -d --no-deps backend
```

在 ECS 安全组开放 80、443 后，用 `https://你的域名` 登录并重新验收。HTTPS 生效后不要再用 HTTP 登录。查看浏览器开发者工具中会话 Cookie 是否有 Secure 标记；上传接近 15MB 上限的文件是否符合预期。

## 11. 数据迁移、备份和更新

### 从 GitHub 启动与从本机搬家不是一回事

仓库中的快照只能恢复快照时刻数据。本地 PostgreSQL 卷、后来上传的简历、后续图谱、`Data/` 新证据和 `.env` 不会随 `git clone` 自动迁移。若要求云端与今天本地完全一致，先停写本地系统，导出 PG，并同步持久化目录，再在云端恢复；不是覆盖几个源码文件就完成。

真正迁移前必须列出：代码提交、PG dump、`Data/`、`backend/data/knowledge-graphs/`、`backend/data/emerging-role-radar/`、`backend/storage/resumes/`、认证 secret 和运行配置。密钥通过安全通道单独传输；真实简历不要经公开 GitHub 中转。

### 日常备份（服务器）

先停止写入端，保证数据库和文件处于相近的同一时刻：

```bash
cd /opt/rolepulse
backup_dir="/root/rolepulse-backup-$(date +%Y%m%d-%H%M%S)"
mkdir -m 700 "$backup_dir"
docker compose stop frontend backend
docker compose exec -T postgres sh -c 'pg_dump -U "$POSTGRES_USER" -d "$POSTGRES_DB" -Fc' > "$backup_dir/postgres.dump"
tar -czf "$backup_dir/files.tar.gz" backend/storage/resumes backend/data/knowledge-graphs backend/data/emerging-role-radar Data
cp .env "$backup_dir/env.backup"
chmod 600 "$backup_dir/"*
git rev-parse HEAD > "$backup_dir/commit.txt"
docker compose start backend frontend
```

逐条检查命令是否成功，备份目录不要放在网页可访问目录中。把备份下载到本地或其他受控存储；备份里有密码和可能的个人数据，不能公开。40GiB 空间下不要无限保存旧备份。

**第一次正式使用前，在另一套隔离环境试恢复备份。** PostgreSQL 初始化脚本只在空数据卷时恢复快照，复制新的 dump 后重启并不会自动更新现有数据库。不要用 `down -v` 作为日常更新办法，它会删除数据卷。

### 更新程序

备份完成后，记录旧 commit，确认服务器没有需要保留的源码改动，再拉取明确审核过的版本。原地更新会遇到运行目录中已跟踪 JSON 被修改的问题，先检查 `git status --short`，不使用 `reset --hard` 粗暴解决。长期应把运行数据移出源码目录，使用固定版本发布。

```bash
cd /opt/rolepulse
git status --short
git pull --ff-only
git lfs pull
docker compose build backend
docker compose build frontend
# 完整模式：docker compose up -d
# 2GB 模式：
docker compose up -d postgres backend-migrate data-archives backend frontend
```

数据库迁移后回退旧代码不一定兼容，失败时按备份的“代码 + 数据库 + 文件 + 配置”整体恢复，不盲目降版本。

## 12. 怎么判断这台 99 元机器够不够

```bash
free -h
df -h /
docker stats --no-stream
docker system df
journalctl -k --since '1 hour ago' | grep -i -E 'out of memory|oom|killed process'
```

| 现象 | 处理 |
|---|---|
| 容器不断重启、OOM、137 退出 | 先减任务并发；仍出现就升级内存 |
| 长期使用 Swap 且操作卡顿 | 升级内存，不继续加 Swap 掩盖问题 |
| 只有大文件/首次加载慢 | 看 3Mbps 带宽、浏览器网络瀑布与 gzip，不能只加 CPU |
| 502 | 检查后端、前端健康和迁移退出码 |
| 网页可打开但登录失败 | 检查账号、secret、HTTPS 与 Secure Cookie；不要把密钥贴进求助日志 |
| LFS 指针/快照缺失 | 先完成 `git lfs pull` 和校验；不是重复 build 就能解决 |
| 模型请求失败 | 单独检查服务商凭证、额度和网络；不要把密钥写到前端 |
| 磁盘增长很快 | 检查镜像、日志、备份；不要随便清理数据库卷 |

在单人正常流程通过后，再用两三个浏览器会话做低并发测试，记录内存峰值、接口耗时和失败率。测试包含简历解析、图谱展示、匹配与一次你确实要用的 AI 流程，不能仅测首页。模型测试需要你另行同意服务、数据与费用。

## 13. 公开上线前最后逐项勾选

- [ ] 明确部署哪个提交；需要的本地功能已整理发布。
- [ ] LFS 下载真实成功，空库恢复与迁移成功。
- [ ] 不再使用公开演示密码；快照中的旧账号、简历与数据授权已核查。
- [ ] 域名与备案满足实际网站用途，HTTPS 有效且有续签安排。
- [ ] 仅 80/443 对公众开放，SSH 限来源，数据库端口只绑定回环。
- [ ] 2GB 降级模式的功能限制已接受，真实业务流程无 OOM。
- [ ] 有可恢复且不只存放在同一台 ECS 的备份。
- [ ] AI 服务密钥只在后端；用户数据发送与费用已确认。

本教程完成的是可复刻操作路径，不代表已经在你的阿里云账号上买服务器、部署或通过容量测试。代码仓库的具体核查结果见同目录《GitHub部署完整性核查-2026-11-13.md》。
