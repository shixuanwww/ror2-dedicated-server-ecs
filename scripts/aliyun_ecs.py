#!/usr/bin/env python3
"""阿里云 ECS 最小命令行工具（纯标准库，HMAC-SHA1 签名）。

凭据只从环境变量读取，不接受命令行参数，避免落进 shell 历史：
    export ALI_AK=<AccessKeyId>
    export ALI_SK=<AccessKeySecret>

用法示例：
    python aliyun_ecs.py regions
    python aliyun_ecs.py balance
    python aliyun_ecs.py describe-instances --region cn-hangzhou
    python aliyun_ecs.py available --region cn-hangzhou --zone cn-hangzhou-a \
        --type ecs.g9i.large
    python aliyun_ecs.py create-image --region cn-hangzhou \
        --instance i-xxx --name game-template
    python aliyun_ecs.py describe-images --region cn-hangzhou --image m-xxx
    python aliyun_ecs.py run-instances --region cn-hangzhou --zone cn-hangzhou-a \
        --type ecs.g9i.large --image m-xxx --sg sg-xxx --vswitch vsw-xxx \
        --name game-server
    python aliyun_ecs.py delete-instance --region cn-hangzhou --instance i-xxx
    python aliyun_ecs.py start-instance  --region cn-hangzhou --instance i-xxx
    python aliyun_ecs.py stop-instance   --region cn-hangzhou --instance i-xxx

注意：
- `DryRunOperation` 是**成功**响应（参数校验通过），不是错误。
- 按量付费实例要求账户余额 >= 100 元，否则报 InvalidAccountStatus.NotEnoughBalance。
"""

import argparse
import base64
import hashlib
import hmac
import json
import os
import sys
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone


def _quote(value):
    return urllib.parse.quote(str(value), safe="~")


def build_signed_url(host, params, secret):
    canonical = "&".join(f"{_quote(k)}={_quote(v)}" for k, v in sorted(params.items()))
    string_to_sign = "GET&" + _quote("/") + "&" + _quote(canonical)
    signature = base64.b64encode(
        hmac.new((secret + "&").encode(), string_to_sign.encode(), hashlib.sha1).digest()
    ).decode()
    return f"https://{host}/?Signature={_quote(signature)}&{canonical}"


def call(host, action, version, extra=None, access_key=None, secret=None):
    access_key = access_key or os.environ.get("ALI_AK")
    secret = secret or os.environ.get("ALI_SK")
    if not access_key or not secret:
        sys.exit("缺少凭据：请先 export ALI_AK / ALI_SK")

    params = {
        "AccessKeyId": access_key,
        "Action": action,
        "Format": "JSON",
        "SignatureMethod": "HMAC-SHA1",
        "SignatureNonce": os.urandom(8).hex(),
        "SignatureVersion": "1.0",
        "Timestamp": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "Version": version,
    }
    if extra:
        params.update({k: v for k, v in extra.items() if v is not None})

    url = build_signed_url(host, params, secret)
    try:
        with urllib.request.urlopen(url, timeout=45) as resp:
            return json.load(resp)
    except urllib.error.HTTPError as exc:
        body = exc.read().decode("utf-8", "replace")
        try:
            return {"__error__": json.loads(body)}
        except json.JSONDecodeError:
            return {"__error__": body[:800]}


def ecs_host(region):
    return f"ecs.{region}.aliyuncs.com"


def show(result):
    print(json.dumps(result, ensure_ascii=False, indent=2))
    if "__error__" in result:
        code = result["__error__"].get("Code") if isinstance(result["__error__"], dict) else ""
        sys.exit(0 if code == "DryRunOperation" else 1)


# ---------------------------------------------------------------- commands

def cmd_balance(args):
    show(call("business.aliyuncs.com", "QueryAccountBalance", "2017-12-14"))


def cmd_regions(args):
    show(call(ecs_host("cn-hangzhou"), "DescribeRegions", "2014-05-26", {"RegionId": "cn-hangzhou"}))


def cmd_describe_instances(args):
    extra = {"RegionId": args.region}
    if args.instance:
        extra["InstanceIds"] = json.dumps([args.instance])
    data = call(ecs_host(args.region), "DescribeInstances", "2014-05-26", extra)
    if "__error__" in data:
        return show(data)
    rows = []
    for item in data.get("Instances", {}).get("Instance", []):
        ips = item.get("PublicIpAddress", {}).get("IpAddress") or []
        rows.append(
            {
                "InstanceId": item.get("InstanceId"),
                "Name": item.get("InstanceName"),
                "Status": item.get("Status"),
                "Type": item.get("InstanceType"),
                "Zone": item.get("ZoneId"),
                "PublicIp": ips[0] if ips else None,
            }
        )
    print(json.dumps(rows, ensure_ascii=False, indent=2))


def cmd_available(args):
    extra = {
        "RegionId": args.region,
        "ZoneId": args.zone,
        "DestinationResource": "InstanceType",
        "ResourceType": "instance",
        "InstanceType": args.type,
        "InstanceChargeType": "PostPaid",
    }
    data = call(ecs_host(args.region), "DescribeAvailableResource", "2014-05-26", extra)
    if "__error__" in data:
        return show(data)
    for az in data.get("AvailableZones", {}).get("AvailableZone", []):
        print("zone", az.get("ZoneId"), az.get("Status"))
        for res in az.get("AvailableResources", {}).get("AvailableResource", []):
            for sub in res.get("SupportedResources", {}).get("SupportedResource", []):
                print("   ", sub.get("Value"), sub.get("Status"))


def cmd_create_image(args):
    extra = {
        "RegionId": args.region,
        "InstanceId": args.instance,
        "ImageName": args.name,
        "Description": args.description or "custom image",
    }
    show(call(ecs_host(args.region), "CreateImage", "2014-05-26", extra))


def cmd_describe_images(args):
    extra = {"RegionId": args.region}
    if args.image:
        extra["ImageId"] = args.image
    data = call(ecs_host(args.region), "DescribeImages", "2014-05-26", extra)
    if "__error__" in data:
        return show(data)
    rows = [
        {
            "ImageId": i.get("ImageId"),
            "Name": i.get("ImageName"),
            "Status": i.get("Status"),
            "SizeGB": i.get("Size"),
            "Created": i.get("CreationTime"),
        }
        for i in data.get("Images", {}).get("Image", [])
        if not args.image or i.get("ImageId") == args.image
    ]
    print(json.dumps(rows, ensure_ascii=False, indent=2))


def cmd_run_instances(args):
    extra = {
        "RegionId": args.region,
        "ZoneId": args.zone,
        "InstanceType": args.type,
        "ImageId": args.image,
        "SecurityGroupId": args.sg,
        "VSwitchId": args.vswitch,
        "SystemDisk.Category": args.disk_category,
        "SystemDisk.Size": str(args.disk_size),
        "InternetChargeType": "PayByTraffic",
        "InternetMaxBandwidthOut": str(args.bandwidth),
        "Amount": "1",
        "InstanceName": args.name,
        "DryRun": "true" if args.dry_run else "false",
    }
    show(call(ecs_host(args.region), "RunInstances", "2014-05-26", extra))


def cmd_delete_instance(args):
    if not args.yes:
        sys.exit("释放不可逆（系统盘一起删除）。确认后加 --yes")
    extra = {"RegionId": args.region, "InstanceId": args.instance, "Force": "true"}
    show(call(ecs_host(args.region), "DeleteInstance", "2014-05-26", extra))


def cmd_start_instance(args):
    show(call(ecs_host(args.region), "StartInstance", "2014-05-26",
              {"RegionId": args.region, "InstanceId": args.instance}))


def cmd_stop_instance(args):
    show(call(ecs_host(args.region), "StopInstance", "2014-05-26",
              {"RegionId": args.region, "InstanceId": args.instance,
               "StoppedMode": "StopCharging"}))


def main():
    parser = argparse.ArgumentParser(description="阿里云 ECS 最小命令行工具")
    sub = parser.add_subparsers(dest="command", required=True)

    sub.add_parser("balance").set_defaults(func=cmd_balance)
    sub.add_parser("regions").set_defaults(func=cmd_regions)

    p = sub.add_parser("describe-instances")
    p.add_argument("--region", required=True)
    p.add_argument("--instance")
    p.set_defaults(func=cmd_describe_instances)

    p = sub.add_parser("available")
    p.add_argument("--region", required=True)
    p.add_argument("--zone", required=True)
    p.add_argument("--type", required=True)
    p.set_defaults(func=cmd_available)

    p = sub.add_parser("create-image")
    p.add_argument("--region", required=True)
    p.add_argument("--instance", required=True)
    p.add_argument("--name", required=True)
    p.add_argument("--description")
    p.set_defaults(func=cmd_create_image)

    p = sub.add_parser("describe-images")
    p.add_argument("--region", required=True)
    p.add_argument("--image")
    p.set_defaults(func=cmd_describe_images)

    p = sub.add_parser("run-instances")
    p.add_argument("--region", required=True)
    p.add_argument("--zone", required=True)
    p.add_argument("--type", required=True)
    p.add_argument("--image", required=True)
    p.add_argument("--sg", required=True)
    p.add_argument("--vswitch", required=True)
    p.add_argument("--name", default="game-server")
    p.add_argument("--disk-category", default="cloud_essd")
    p.add_argument("--disk-size", type=int, default=40)
    p.add_argument("--bandwidth", type=int, default=100)
    p.add_argument("--dry-run", action="store_true")
    p.set_defaults(func=cmd_run_instances)

    for name, func in (("delete-instance", cmd_delete_instance),
                       ("start-instance", cmd_start_instance),
                       ("stop-instance", cmd_stop_instance)):
        p = sub.add_parser(name)
        p.add_argument("--region", required=True)
        p.add_argument("--instance", required=True)
        p.set_defaults(func=func)
        if name == "delete-instance":
            p.add_argument("--yes", action="store_true")

    args = parser.parse_args()
    args.func(args)


if __name__ == "__main__":
    main()
