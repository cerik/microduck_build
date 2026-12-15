# radxa/tools · 板端网络与串口
## 网络（netplan，本镜像不需要 NetworkManager）
```bash
sudo python3 wifi-set.py "SSID" "密码"     # 换 WiFi / 增加网络
sudo python3 wifi-set.py --list
sudo python3 wifi-set.py --keep "已有SSID"
sudo python3 fixed-ip.py                   # 两个网络各要一个固定地址（路由器无法按 SSID 分支时）
sudo python3 fixed-ip.py --list
sudo python3 fixed-ip.py --add "SSID" "密码"
```
两个脚本原子写 netplan 并 `fsync`；改网前确保有 USB 串口或本地终端，避免 SSH 失联。
## USB-C 串口控制台
[`serial-console.ps1`](serial-console.ps1) 在 Windows 上经 115200 的 USB-C gadget 登录板子并执行命令：
```powershell
.\serial-console.ps1 -Port COM12 -Login
.\serial-console.ps1 -Port COM12 -Cmd @("ip -br addr", "ls /etc/netplan")
```
密码不在脚本里；登录时用 `-Pass` 传入或按提示输入。串口控制台和无线 SSH 的排查见 [`docs/bringup/06-RadxaZero3W-调试控制台.md`](../../docs/bringup/06-RadxaZero3W-调试控制台.md)。
