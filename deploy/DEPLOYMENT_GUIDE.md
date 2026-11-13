# RolePulse 云端部署与维护：从零到可访问

本指南对应 2026-11-13 的香港单机部署。目标网站：`https://rstar.ink`；`www.rstar.ink` 同样可用。服务器：腾讯云轻量应用服务器，中国香港，Ubuntu 24.04 LTS，2 核 / 8 GB / 80 GB，公网 IPv4 `43.161.198.94`。

## 1. 先理解保存在哪里

| 内容 | 保存位置 | 更新源码是否覆盖 |
|---|---|---|
| 代码、测试、部署脚本 | 私有 GitHub `RuixinZhao/rolepulse-production` | 按提交发布 |
| 本地生产工作目录 | `/Users/zhaoruixin/Desktop/graph/rolepulse-production` | 在这里维护 |
| 原本地工程 | `/Users/zhaoruixin/Desktop/graph/jobgraph-kg` | 保留，未替换 |
| 服务器各版本 | `/opt/rolepulse/releases/<版本号>` | 新建目录，不覆盖旧版本 |
| 当前版本入口 | `/opt/rolepulse/current` | 成功发布后切换 |
| PostgreSQL、图谱、证据、简历、密钥 | `/opt/rolepulse/shared` | 保留 |
| 服务器备份 | `/var/backups/rolepulse` | 首份基线 + 最近 14 份完整备份 |
| 部署前本地备份 | `/Users/zhaoruixin/Desktop/graph/outputs/production_release_20261113` | 单独保留，不提交 Git |

**GitHub 保存代码不等于保存完整网站数据。** 当前完整网站需要“同一版本源码 + 数据库备份 + runtime 文件备份 + 环境配置”。真实简历、证据归档、数据库和 `.env` 不应进入 GitHub，即使仓库是私有的。

本次保留了测试、迁移、数据格式规范、示例与维护脚本；排除了旧的大型快照、运行缓存、依赖目录、构建产物、临时文件和运行数据。历史 `quickstart` 文档为兼容开发记录保留，但需要另备旧快照，**本服务器使用 `deploy/compose.yml`**。

## 2. 购买与域名

1. 服务器选择中国香港、Ubuntu 24.04 LTS、至少 8 GB 内存。当前 2 核适合小规模演示；大量采集、图谱生成等任务应控制并发。
2. 保存 SSH 私钥 `graph_hk.pem`，不要发到 GitHub、聊天或其他服务器。
3. 域名在阿里云购买、服务器在腾讯云，两者可以搭配。域名在注册商处保持正常并完成要求的实名认证。
4. 到阿里云域名控制台，打开 `rstar.ink → 解析`，添加：

| 类型 | 主机记录 | 记录值 | TTL |
|---|---|---|---|
| A | @ | 43.161.198.94 | 10 分钟 |
| A | www | 43.161.198.94 | 10 分钟 |

5. 腾讯云实例防火墙放通 TCP 80、443。SSH 22 使用密钥登录；数据库 5432、Neo4j 7474/7687、应用 5172/5173 不开放公网。Compose 只将应用端口绑定到 `127.0.0.1`。

地域、价格与可售配置以购买页面为准。本指南不自动购买服务，不涉及大陆 CDN 接入。服务器有效期见腾讯云控制台；当前购买到期时间为 2026-12-13 23:10:28。

## 3. 在 Mac 登录服务器

打开“终端”，输入：

```bash
chmod 600 ~/Downloads/graph_hk.pem
ssh -i ~/Downloads/graph_hk.pem -o IdentitiesOnly=yes ubuntu@43.161.198.94
```

看到 `ubuntu@...` 提示符后，命令才是在服务器执行。首次主机指纹应与云控制台提供的指纹核对；以后如果提示主机密钥变化，先查明原因，不要直接删掉检查。

以下“服务器执行”与“Mac 执行”不可混淆。

## 4. 全新服务器安装基础环境

**当前服务器已安装，不要重复执行这一节。**

从可信的本地私有仓库把 `deploy/setup-ubuntu.sh` 上传至全新 Ubuntu 24.04 amd64 服务器，然后执行：

```bash
# Mac 执行
cd /Users/zhaoruixin/Desktop/graph/rolepulse-production
scp -i ~/Downloads/graph_hk.pem deploy/setup-ubuntu.sh ubuntu@43.161.198.94:/tmp/rolepulse-setup.sh
ssh -i ~/Downloads/graph_hk.pem ubuntu@43.161.198.94
```

```bash
# 服务器执行，仅限全新主机
sudo bash /tmp/rolepulse-setup.sh
```

脚本从 Ubuntu 和 Docker 官方源安装 Docker Engine、Compose、Git、Git LFS、Nginx、Certbot。它会拒绝覆盖已有生产版本。当前机器已有 swap，Docker 日志限制为每容器 3 × 10 MB。

参考安装源：[Docker Ubuntu 安装文档](https://docs.docker.com/engine/install/ubuntu/)。

## 5. 首次部署：先恢复数据，再启动应用

本次已由部署过程执行。换机器时请准备一份完整服务器备份，不要只复制 GitHub 目录。

1. 在 Mac 克隆私有仓库：`git clone https://github.com/RuixinZhao/rolepulse-production.git`。使用自己的 GitHub 登录凭据，不把 Token 写进代码或 URL。
2. 选定已通过测试的提交，用 `git archive` 打包，传到服务器 `/opt/rolepulse/releases/<版本号>`。不要直接用 Mac 的默认 `tar` 打包目录：其 `._` 元数据文件可能干扰 Python 迁移与爬虫扫描。
3. 创建受限的 `/opt/rolepulse/shared`（权限 700），恢复 `runtime.tar.gz` 的内容。
4. 确保 `backend.env` 和 `compose.env` 为 600 权限。`AUTH_LOOKUP_SECRET` 必须与原数据库一致，否则已有账号查询会失配。
5. `compose.env` 保存 PostgreSQL 与 Neo4j 密码；`backend.env` 保存数据库连接、后端模型密钥和账号配置。示例可参照根目录和 backend 的 `.env.example`；不要把真实配置放进发布目录。
6. 首先只启动 PostgreSQL 和 Neo4j，再将 `postgres.dump` 恢复到**空库**：

```bash
# 服务器执行，替换版本号
cd /opt/rolepulse/releases/你的版本号
export RELEASE_ID="$(basename "$PWD")"
COMPOSE=(sudo -E docker compose --env-file /opt/rolepulse/shared/compose.env -f deploy/compose.yml)
"${COMPOSE[@]}" up -d --wait postgres neo4j
# 必须先确认是全新的空数据库；不要对正在使用的数据库运行初始化恢复。
"${COMPOSE[@]}" exec -T postgres pg_restore --exit-on-error --no-owner -U jobgraph -d jobgraph_kg < /安全位置/postgres.dump
"${COMPOSE[@]}" build backend frontend
"${COMPOSE[@]}" run --rm --no-deps backend python -m alembic upgrade head
"${COMPOSE[@]}" up -d --no-build --wait --wait-timeout 240
```

`shared/backend-data` 对应图谱与本地索引，`shared/Data` 对应来源证据，`shared/resumes` 对应保留的原始简历。PostgreSQL 是业务主库。Neo4j 是镜像，来源 JSON 不由 Neo4j 替代。

7. 新服务器恢复完成后，应轮换配置的演示账号密码并使旧会话失效：先配置符合“大写 + 小写 + 数字，至少 8 位”的密码，再在对应 Compose 上执行：

```bash
"${COMPOSE[@]}" exec -T backend python < deploy/rotate-demo-passwords.py
```

该脚本只修改配置中的 candidate / HR / admin 三个账号，不改变其他用户。账号配置和维护凭据不进入 GitHub。

## 6. HTTPS 和访问保护

1. 先安装 `deploy/nginx-http.conf` 到 `/etc/nginx/sites-available/rolepulse`，链接到 `sites-enabled/rolepulse`；停用默认站点链接。
2. 创建 `/var/www/letsencrypt`。执行 `sudo nginx -t`，首次从回环地址改为公网监听时重启 Nginx。仅 reload 可能因旧监听仍占用端口而失败。
3. 确认公网可以读取 `http://rstar.ink/.well-known/acme-challenge/` 下的测试文件。
4. 申请免费证书：

```bash
sudo certbot certonly --webroot -w /var/www/letsencrypt \
  -d rstar.ink -d www.rstar.ink --agree-tos --register-unsafely-without-email
```

当前证书配置为自动续期，不提供邮箱，因此应自行关注续期状态；域名会出现在公开证书透明度日志中。

5. 执行 `sudo htpasswd -cB /etc/nginx/rolepulse.htpasswd demo`，手动输入网关密码。已有文件时去掉 `-c`，避免覆盖其他访问账号。
6. 设置 `sudo chown root:www-data /etc/nginx/rolepulse.htpasswd` 与 `sudo chmod 640 /etc/nginx/rolepulse.htpasswd`。
7. 用 `deploy/nginx-https.conf` 替换站点配置，执行 `sudo nginx -t && sudo systemctl reload nginx`。
8. Certbot 的 `/etc/letsencrypt/renewal-hooks/deploy/reload-nginx` 内容为：

```sh
#!/bin/sh
nginx -t && systemctl reload nginx
```

给予执行权限，启用 `sudo systemctl enable --now certbot.timer`。

浏览器先弹出站点访问密码，再出现 RolePulse 自己的登录页。网关保护适合当前邀请制演示；部分业务接口的角色权限仍需进一步统一，未完成前不要撤掉这道保护或把访问密码公开传播。

## 7. 日常更新：固定五步

**今后在 `rolepulse-production` 目录维护。** 原工程修改不会自动同步；有需要的更改先检查后移入新仓库。服务器不会在 GitHub 一推送时自动更新，避免未经验证的提交直接上线。

```bash
# Mac 执行
cd /Users/zhaoruixin/Desktop/graph/rolepulse-production/frontend
pnpm install --frozen-lockfile
pnpm lint
pnpm typecheck
pnpm test:unit
pnpm test:e2e
pnpm build
cd ..
# 后端有改动时，在具备依赖的测试环境运行 backend/tests。
git status
# 先检查下面内容，确认没有密码、真实简历或数据归档
git diff
# 只加入确认过的文件，也可以逐个指定文件名
git add 已检查的文件路径
git commit -m "说明本次修改和验证"
git push origin main
bash deploy/publish.sh
```

发布脚本会检查工作区干净、提交已推送到 `origin/main`，打包该提交，上传到新版本目录，构建镜像，备份旧状态，执行数据库迁移，等待应用健康，最后切换 `current`。构建期间旧站继续服务；备份与切换期间会有短暂维护中断，不是零停机部署。

服务器只接收确定提交的代码包；不保存 GitHub 写权限 Token，也不需要能访问所有仓库的 SSH 密钥。更新后的数据一直留在 shared 中。

## 8. 检查服务与故障排查

```bash
# 服务器执行
cd /opt/rolepulse/current
export RELEASE_ID="$(basename "$(pwd -P)")"
COMPOSE=(sudo -E docker compose --env-file /opt/rolepulse/shared/compose.env -f deploy/compose.yml)
"${COMPOSE[@]}" ps
"${COMPOSE[@]}" logs --tail=100 backend
"${COMPOSE[@]}" logs --tail=100 frontend
curl -fsS http://127.0.0.1:5172/api/v1/health
sudo nginx -t
sudo systemctl status nginx --no-pager
free -h
df -h /
```

- 浏览器 401 并询问账号：正常的网关保护，使用单独的 `demo` 访问密码。
- 502：先检查 backend/frontend 是否健康，再检查 Nginx 日志。
- 域名打不开而 IP 能通：检查 A 记录、DNS 缓存、实名认证状态和 80/443 防火墙。
- 登录失败：区分网关密码与站内密码；检查账号类型，别反复尝试触发锁定。
- AI 功能报错：检查服务器 backend.env 的对应密钥、余额与供应商可用性。部署验收不调用付费模型，不能据此承诺供应商可用性或模型效果。
- 旧的长任务因服务器重启中断：查看任务终态与已有产物，再按页面提供的重试流程处理；不要盲目重复提交采集。
- 日志可能包含业务信息，分享前脱敏。不要执行 `docker compose config` 后把完整结果发出去，它会展开环境密钥；只验证配置用 `config --quiet`。

## 9. 备份与回滚

### 手动/定时备份

```bash
sudo bash /opt/rolepulse/current/deploy/backup.sh
sudo systemctl status rolepulse-backup.timer --no-pager
sudo journalctl -u rolepulse-backup.service -n 40 --no-pager
sudo ls -lh /var/backups/rolepulse/latest/
```

每日北京时间 04:15 执行，备份期间会短暂停止应用写入与 Neo4j。内容含 PostgreSQL 逻辑备份、runtime 文件、环境密钥、Neo4j 数据、Nginx/TLS 配置和发布编号，权限仅 root。磁盘小于 5 GiB 时备份会拒绝执行，应关注失败日志。仅完整备份参与保留策略。

**同一服务器备份不能防止整台服务器丢失。** 本次还保留了部署前本机副本。之后应定期将最新完整备份安全下载到本机；不要通过普通网页公开备份目录。

### 只回滚代码

```bash
sudo bash /opt/rolepulse/current/deploy/rollback.sh
```

脚本要求已有 previous 版本、迁移文件一致且旧镜像仍在。回滚前再备份，保留当前业务数据。迁移不同会拒绝自动回滚，避免旧代码与新库结构冲突。

### 涉及数据库结构的恢复

1. 保留故障现场并额外备份；确定需要恢复的时间点和会丢失的后续写入。
2. 在独立数据库/新服务器试恢复完整备份并验证，不直接覆盖生产。
3. 使用备份 RELEASE.json 对应的源码与镜像，恢复 PostgreSQL 和同一时点的 runtime。
4. 验证登录、图谱、证据、简历与后台任务后再切换。

故意不提供一条直接覆盖现有数据库的命令；数据库恢复会影响备份之后的新数据，必须先选择恢复点。

## 10. 本次验收范围与限制

验收记录见 `deploy/VERIFICATION.md`。覆盖源码构建、单元/页面测试、迁移、登录、目录与图谱读取、数据数量、HTTPS 和备份。没有主动调用付费 AI、执行真实采集或让用户简历发送到模型供应商。

当前为小规模受保护演示部署，不是经过并发压力测试和全量权限审计的公开服务。首次构建需要下载依赖；运行模型请求和云资源可能产生后续费用。请在服务器到期前续费或导出最新备份。


## 11. 简历档案与模型切换（2026-11-14）

个人用户进入“简历解析”顶部的“我的简历档案”，可切换查看历史文件、下载、授权加入／退出人才库或删除。默认私有；HR 与专家进入“授权人才库”只能看到本人主动分享的档案。退出人才库后，旧详情／下载请求失效，人才报告同步移除对应条目。以前已删除的原文件需要本人重新上传；画像仍可查看。删除线上数据不追溯撤销已下载副本，受限备份按既定保留策略轮换。

本次香港服务器无法连接历史星火地址，因此经授权使用 DeepSeek。服务器 `/opt/rolepulse/shared/backend.env` 设置 `BACKEND_LLM_PROVIDER=deepseek`，复用已有简历模型的 Base URL、Key 与 Model；保留全部 SPARK_* 配置。需要切回时只将提供方改为 spark 并重建后端容器（先确认供应商网络恢复）。不要把真实配置提交 Git。

只设置环境文件并不会更新已运行容器。按第 7 节发布新版本，让 Compose 重新创建后端。每次更新先跑测试、提交和推送私有仓库，然后执行 `bash deploy/publish.sh`；共享数据库、简历和配置不在发布归档内，不会被代码覆盖。

图谱任务重启中断后在后台监控标记失败，保留已保存图谱，不会自动重试全库。图谱正常版本 ID 的 `_v1`、`_v2` 不代表岗位不通用；发布筛选看岗位展示名里的明确公司、品牌、招聘届次或岗位编号，并保留历史版本。
