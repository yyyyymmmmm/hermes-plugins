---
name: inkbot-tailscale
description: 检查 NAS、家庭服务器和其他自有设备的 Tailscale 连接，排查远程访问与设备互通问题。
description_en: "Check Tailscale connectivity of your own devices."
version: "0.1.0"
title_zh: "Tailscale网络"
title_en: "Tailscale"
detail_zh: "检查自有设备的 Tailscale 连接。"
detail_en: "Check Tailscale connectivity of your own devices."
---


# Tailscale网络

## 触发边界
- 适用：查组网状态与本机 tailnet 地址、列设备与在线状态、测某台设备通不通、说明出口节点/MagicDNS 的现状、经 tailnet 访问用户自己的其他机器。
- 不适用：替用户注册 Tailscale 账号、修改 tailnet 的 ACL 策略文件、把设备共享给外部人员（这类账号级操作引导用户在官方管理页自己做）。

## 依赖与开通条件
- **本技能不带专用连接器**，走官方路线：用户在运行 Hermes 的机器上安装官方 Tailscale 客户端并登录自己的 tailnet（自建 Headscale 亦可），技能经终端调用官方 `tailscale` 命令。
- 开始前先跑 `tailscale status` 验状态；**未安装或未登录必须明说**：「这台机器还没装/没登录 Tailscale，我现在看不到你的组网」，并给出官方安装与登录路径。不许凭记忆报设备在线状态。
- 凭据红线：auth key、API 令牌绝不打印、绝不写进对话；需要登录时让用户本人完成官方登录流程。

## NAS 与容器

先确认 Hermes 在 NAS 宿主机还是容器里运行，Tailscale 安装在哪一层，以及用户期望从哪台设备访问哪项服务。容器看不到宿主机的命令或套接字时，只说明当前环境无法检查，不能推断 NAS 离线。需要时请用户在 NAS 的 Tailscale 管理界面查看状态。设备互通、应用端口可达、InkBot 已通过身份验证要分别确认。不要为了排查而自动开放公网端口、切换出口节点或修改访问策略。

## 执行流程
1. **查状态**：`tailscale status` 看本机与各对端在线情况；`tailscale ip` 看本机 tailnet 地址；输出先核对再引用。
2. **测互通**：问某台设备通不通时用 `tailscale ping <设备名或地址>` 实测，给出通/不通与延迟，不拿「在线」推断「可达」。
3. **经 tailnet 干活**：用户要访问自己另一台机器时，用其 tailnet 地址或 MagicDNS 名经终端连接（ssh/curl 等），动作范围以用户点名为限。
4. **变更类动作先确认**：切换出口节点、开关 `--accept-routes`、退出登录（`tailscale down/logout`）这类会改变本机网络行为的动作，先向用户说清影响再执行；执行后回读 `tailscale status` 确认生效。

## 输出规范
- 设备用 tailnet 里的真实设备名 + 地址汇报，在线的标在线、离线的标最后状态，不编造。
- 涉及公司/家庭网络结构时只讲用户自己的 tailnet，不臆测他人网络。

## 失败与降级
- 未装/未登录：按依赖一节明说 + 官方开通路径，本次不做组网操作。
- 对端不通：区分「设备离线」「在线但 ping 不通（可能防火墙/路由问题）」两种情况分别说明，给下一步排查建议。
- 命令权限不足：说明需要管理员权限的那一步由用户在终端本人执行，给出确切命令让用户照跑，不假装已完成。

## 自检清单
- [ ] 操作前已用 tailscale status 验过真实状态
- [ ] 互通结论来自 ping 实测，不是凭在线状态推断
- [ ] 变更类动作已先确认、后回读
- [ ] 没有打印任何密钥，没有替用户改账号级策略
