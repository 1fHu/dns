#!/usr/bin/env python3
"""DNS testing tool with configurable DNS servers."""
from __future__ import annotations

import argparse
import ipaddress
import json
import sys
import time
from pathlib import Path
from typing import Dict, List, Tuple

try:
    import dns.exception
    import dns.resolver
except ImportError:
    print(
        "Missing dependency: dnspython. Install with: pip install -r requirements.txt",
        file=sys.stderr,
    )
    sys.exit(1)

ServerEntry = Dict[str, object]
ServerStore = Dict[str, ServerEntry]

DEFAULT_SERVERS: ServerStore = {
    "aliyun_primary": {"ip": "223.5.5.5", "port": 53, "provider": "Alibaba Public DNS"},
    "aliyun_secondary": {"ip": "223.6.6.6", "port": 53, "provider": "Alibaba Public DNS"},
    "google_primary": {"ip": "8.8.8.8", "port": 53, "provider": "Google Public DNS"},
    "google_secondary": {"ip": "8.8.4.4", "port": 53, "provider": "Google Public DNS"},
    "cloudflare_primary": {
        "ip": "1.1.1.1",
        "port": 53,
        "provider": "Cloudflare Public DNS",
    },
    "cloudflare_secondary": {
        "ip": "1.0.0.1",
        "port": 53,
        "provider": "Cloudflare Public DNS",
    },
}


def default_servers_copy() -> ServerStore:
    return json.loads(json.dumps(DEFAULT_SERVERS))


def validate_ip(value: str) -> str:
    try:
        return str(ipaddress.ip_address(value))
    except ValueError as exc:
        raise ValueError(f"Invalid IP address: {value}") from exc


def validate_port(value: int) -> int:
    if value < 1 or value > 65535:
        raise ValueError(f"Invalid port: {value}. Valid range is 1-65535.")
    return value


def normalize_server_entry(name: str, entry: ServerEntry) -> ServerEntry:
    if not isinstance(name, str) or not name.strip():
        raise RuntimeError("Server name must be a non-empty string.")
    if not isinstance(entry, dict):
        raise RuntimeError(f"Server '{name}' config must be a JSON object.")

    ip_value = str(entry.get("ip", "")).strip()
    if not ip_value:
        raise RuntimeError(f"Server '{name}' is missing 'ip'.")

    port_raw = entry.get("port", 53)
    try:
        port_value = int(port_raw)
    except (TypeError, ValueError) as exc:
        raise RuntimeError(f"Server '{name}' has invalid 'port': {port_raw}") from exc

    provider_value = str(entry.get("provider", "Custom DNS")).strip() or "Custom DNS"

    return {
        "ip": validate_ip(ip_value),
        "port": validate_port(port_value),
        "provider": provider_value,
    }


def save_server_store(config_path: Path, servers: ServerStore) -> None:
    ordered = {name: servers[name] for name in sorted(servers)}
    config_path.parent.mkdir(parents=True, exist_ok=True)
    config_path.write_text(
        json.dumps(ordered, indent=2, ensure_ascii=True) + "\n",
        encoding="utf-8",
    )


def load_server_store(config_path: Path) -> ServerStore:
    if not config_path.exists():
        servers = default_servers_copy()
        save_server_store(config_path, servers)
        return servers

    raw = config_path.read_text(encoding="utf-8").strip()
    if not raw:
        servers = default_servers_copy()
        save_server_store(config_path, servers)
        return servers

    try:
        data = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise RuntimeError(f"Invalid JSON in '{config_path}': {exc}") from exc

    if not isinstance(data, dict):
        raise RuntimeError("Config root must be a JSON object.")

    normalized: ServerStore = {}
    for name, entry in data.items():
        normalized[name] = normalize_server_entry(name, entry)

    if not normalized:
        normalized = default_servers_copy()
        save_server_store(config_path, normalized)

    return normalized


def parse_direct_server(value: str) -> Tuple[str, int]:
    text = value.strip()
    if not text:
        raise ValueError("Server value cannot be empty.")

    if text.startswith("["):
        if "]" not in text:
            raise ValueError("Invalid IPv6 server format. Use [ipv6]:port.")
        host, remainder = text[1:].split("]", 1)
        ip = validate_ip(host.strip())
        if not remainder:
            return ip, 53
        if not remainder.startswith(":"):
            raise ValueError("Invalid server format after ']'.")
        try:
            port = int(remainder[1:])
        except ValueError as exc:
            raise ValueError(f"Invalid port: {remainder[1:]}") from exc
        return ip, validate_port(port)

    if text.count(":") == 1:
        host, port_text = text.rsplit(":", 1)
        try:
            ip = validate_ip(host.strip())
        except ValueError:
            return validate_ip(text), 53
        try:
            port = int(port_text)
        except ValueError as exc:
            raise ValueError(f"Invalid port: {port_text}") from exc
        return ip, validate_port(port)

    return validate_ip(text), 53


def resolve_server_spec(server_spec: str, servers: ServerStore) -> Tuple[str, str, int, str]:
    if server_spec in servers:
        entry = servers[server_spec]
        return (
            server_spec,
            str(entry["ip"]),
            int(entry["port"]),
            str(entry["provider"]),
        )

    ip, port = parse_direct_server(server_spec)
    return (server_spec, ip, port, "Direct input")


def normalize_domain(domain: str) -> str:
    value = domain.strip().rstrip(".")
    if not value:
        raise ValueError("Domain cannot be empty.")
    return value


def query_dns_a(domain: str, dns_ip: str, dns_port: int, timeout: float) -> Tuple[List[str], float]:
    resolver = dns.resolver.Resolver(configure=False)
    resolver.nameservers = [dns_ip]
    resolver.port = dns_port
    resolver.timeout = timeout
    resolver.lifetime = timeout

    start = time.perf_counter()
    answer = resolver.resolve(domain, "A")
    elapsed_ms = (time.perf_counter() - start) * 1000
    ips = sorted({record.to_text() for record in answer})
    return ips, elapsed_ms


def preferred_server_name(servers: ServerStore) -> str:
    for candidate in ("aliyun_primary", "google_primary", "cloudflare_primary"):
        if candidate in servers:
            return candidate
    return sorted(servers.keys())[0]


def cmd_list_servers(_args: argparse.Namespace, _config: Path, servers: ServerStore) -> int:
    if not servers:
        print("No DNS servers are configured.")
        return 0

    print("Configured DNS servers:")
    for name in sorted(servers):
        entry = servers[name]
        print(f"- {name}: {entry['ip']}:{entry['port']} ({entry['provider']})")
    return 0


def cmd_add_server(args: argparse.Namespace, config: Path, servers: ServerStore) -> int:
    name = args.name.strip()
    if not name:
        print("Server name cannot be empty.", file=sys.stderr)
        return 1

    if name in servers and not args.overwrite:
        print(
            f"Server '{name}' already exists. Use --overwrite to replace it.",
            file=sys.stderr,
        )
        return 1

    try:
        ip = validate_ip(args.ip.strip())
        port = validate_port(args.port)
    except ValueError as exc:
        print(str(exc), file=sys.stderr)
        return 1

    provider = args.provider.strip() if args.provider else "Custom DNS"
    servers[name] = {"ip": ip, "port": port, "provider": provider}
    save_server_store(config, servers)

    print(f"Saved server '{name}' => {ip}:{port} ({provider})")
    return 0


def cmd_remove_server(args: argparse.Namespace, config: Path, servers: ServerStore) -> int:
    name = args.name.strip()
    if name not in servers:
        print(f"Server '{name}' was not found.", file=sys.stderr)
        return 1

    del servers[name]
    save_server_store(config, servers)
    print(f"Removed server '{name}'.")
    return 0


def cmd_reset_servers(_args: argparse.Namespace, config: Path, _servers: ServerStore) -> int:
    servers = default_servers_copy()
    save_server_store(config, servers)
    print("DNS server list has been reset to defaults.")
    return 0


def cmd_query(args: argparse.Namespace, _config: Path, servers: ServerStore) -> int:
    if args.timeout <= 0:
        print("Timeout must be greater than 0.", file=sys.stderr)
        return 1

    if args.server and args.all_servers:
        print("Use either --server or --all-servers, not both.", file=sys.stderr)
        return 1

    domain = normalize_domain(args.domain)

    targets: List[Tuple[str, str, int, str]] = []
    if args.server:
        try:
            targets.append(resolve_server_spec(args.server, servers))
        except ValueError as exc:
            print(str(exc), file=sys.stderr)
            return 1
    elif args.all_servers:
        for name in sorted(servers):
            entry = servers[name]
            targets.append((name, str(entry["ip"]), int(entry["port"]), str(entry["provider"])))
    else:
        name = preferred_server_name(servers)
        entry = servers[name]
        targets.append((name, str(entry["ip"]), int(entry["port"]), str(entry["provider"])))

    if args.ip_only and len(targets) != 1:
        print("--ip-only can only be used when querying exactly one server.", file=sys.stderr)
        return 1

    success_count = 0

    for name, dns_ip, dns_port, provider in targets:
        try:
            ips, elapsed_ms = query_dns_a(domain, dns_ip, dns_port, args.timeout)
            if not ips:
                if not args.ip_only:
                    print(
                        f"[FAIL] server={name} ({provider}, {dns_ip}:{dns_port}) "
                        f"domain={domain} reason=No A records"
                    )
                continue

            success_count += 1
            if args.ip_only:
                print("\n".join(ips))
            else:
                print(
                    f"[OK] server={name} ({provider}, {dns_ip}:{dns_port}) "
                    f"domain={domain} ip={', '.join(ips)} latency={elapsed_ms:.2f}ms"
                )
        except dns.resolver.NXDOMAIN:
            if not args.ip_only:
                print(
                    f"[FAIL] server={name} ({provider}, {dns_ip}:{dns_port}) "
                    f"domain={domain} reason=NXDOMAIN"
                )
        except dns.resolver.NoAnswer:
            if not args.ip_only:
                print(
                    f"[FAIL] server={name} ({provider}, {dns_ip}:{dns_port}) "
                    f"domain={domain} reason=NoAnswer"
                )
        except (dns.resolver.NoNameservers, dns.resolver.LifetimeTimeout, dns.exception.Timeout) as exc:
            if not args.ip_only:
                print(
                    f"[FAIL] server={name} ({provider}, {dns_ip}:{dns_port}) "
                    f"domain={domain} reason={type(exc).__name__}: {exc}"
                )
        except dns.exception.DNSException as exc:
            if not args.ip_only:
                print(
                    f"[FAIL] server={name} ({provider}, {dns_ip}:{dns_port}) "
                    f"domain={domain} reason={type(exc).__name__}: {exc}"
                )

    if success_count == 0:
        return 1
    if success_count < len(targets):
        return 2
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="DNS testing utility with configurable DNS servers."
    )
    parser.add_argument(
        "--config",
        default="dns_servers.json",
        help="Path to DNS config JSON. Default: dns_servers.json",
    )

    subparsers = parser.add_subparsers(dest="command", required=True)

    list_parser = subparsers.add_parser("list-servers", help="Show configured DNS servers")
    list_parser.set_defaults(func=cmd_list_servers)

    add_parser = subparsers.add_parser("add-server", help="Add or update one DNS server")
    add_parser.add_argument("name", help="Server name, example: my_dns")
    add_parser.add_argument("ip", help="DNS server IP, example: 8.8.8.8")
    add_parser.add_argument("--port", type=int, default=53, help="DNS port, default: 53")
    add_parser.add_argument("--provider", default="Custom DNS", help="Provider label")
    add_parser.add_argument(
        "--overwrite",
        action="store_true",
        help="Overwrite existing server with the same name",
    )
    add_parser.set_defaults(func=cmd_add_server)

    remove_parser = subparsers.add_parser("remove-server", help="Remove one DNS server")
    remove_parser.add_argument("name", help="Server name to remove")
    remove_parser.set_defaults(func=cmd_remove_server)

    reset_parser = subparsers.add_parser("reset-servers", help="Reset server list to defaults")
    reset_parser.set_defaults(func=cmd_reset_servers)

    query_parser = subparsers.add_parser("query", help="Resolve a domain and return A record IPs")
    query_parser.add_argument("domain", help="Domain to query, example: baidu.com")
    query_parser.add_argument(
        "--server",
        help="Server name in config, or direct server IP, or IP:port",
    )
    query_parser.add_argument(
        "--all-servers",
        action="store_true",
        help="Query all configured servers",
    )
    query_parser.add_argument(
        "--timeout",
        type=float,
        default=3.0,
        help="DNS query timeout in seconds, default: 3.0",
    )
    query_parser.add_argument(
        "--ip-only",
        action="store_true",
        help="Print only IP addresses (single server only)",
    )
    query_parser.set_defaults(func=cmd_query)

    return parser


def main(argv: List[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    config_path = Path(args.config).expanduser()

    try:
        servers = load_server_store(config_path)
    except (RuntimeError, ValueError) as exc:
        print(f"Config error: {exc}", file=sys.stderr)
        return 1

    try:
        return int(args.func(args, config_path, servers))
    except ValueError as exc:
        print(f"Input error: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
