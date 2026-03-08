# DNS Tester

A complete command-line DNS testing tool that supports custom DNS servers.

## Features
- Built-in preset servers: Alibaba, Google, Cloudflare
- Add, remove, and reset DNS server definitions
- Query one domain through one or multiple DNS servers
- Return A record IP addresses (for example: `123.32.12.2`)
- Optional `--ip-only` output mode for scripts

## Project Files
- `dns_tester.py`: Main program
- `dns_servers.json`: DNS server configuration
- `requirements.txt`: Python dependency list

## Install
```bash
python -m pip install -r requirements.txt
```

## Usage
List DNS servers:
```bash
python dns_tester.py list-servers
```

Query one domain with default server:
```bash
python dns_tester.py query baidu.com
```

Query one domain with a specified preset server:
```bash
python dns_tester.py query baidu.com --server aliyun_primary
```

Query one domain and print only IPs:
```bash
python dns_tester.py query baidu.com --server aliyun_primary --ip-only
```

Query one domain with a direct DNS IP:
```bash
python dns_tester.py query baidu.com --server 8.8.8.8
```

Query one domain with a direct DNS IP and custom port:
```bash
python dns_tester.py query baidu.com --server 8.8.8.8:53
```

Query one domain across all configured servers:
```bash
python dns_tester.py query baidu.com --all-servers
```

Add your own DNS server:
```bash
python dns_tester.py add-server my_dns 114.114.114.114 --provider "My Provider"
```

Remove a DNS server:
```bash
python dns_tester.py remove-server my_dns
```

Reset servers to defaults:
```bash
python dns_tester.py reset-servers
```

## Config Format (`dns_servers.json`)
```json
{
  "my_dns": {
    "ip": "114.114.114.114",
    "port": 53,
    "provider": "My Provider"
  }
}
```
