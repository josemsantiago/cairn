"""AWS read-only discovery. Lazy boto3, observe-only calls, short of any write.

Runs only when a caller with credentials constructs it; it never provisions or
changes anything. The credential chain is the caller's own (a role, a profile),
not something Cairn stores.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Optional


@dataclass
class AwsReadOnly:
    session: Optional[object] = None  # a boto3.Session; created lazily if None
    profile: Optional[str] = None
    region: str = "us-east-1"

    def inventory(self) -> dict:
        import boto3  # lazy: importing this module never requires boto3

        session = self.session or boto3.Session(profile_name=self.profile,
                                                 region_name=self.region)
        identity = session.client("sts").get_caller_identity()
        regions = [r["RegionName"]
                   for r in session.client("ec2").describe_regions()["Regions"]]
        return {
            "account": identity["Account"],
            "arn": identity["Arn"],
            "regions": sorted(regions),
        }


@dataclass
class AwsCli:
    """The same read-only inventory through the AWS CLI, for machines without boto3.

    Uses the CLI's own credential chain (SSO, profile, or role). Every command
    is a fixed describe or get call; nothing here can change an account.
    """
    profile: Optional[str] = None
    region: Optional[str] = None

    def _run(self, *args: str) -> dict:
        import json
        import subprocess

        argv = ["aws", *args, "--output", "json"]
        if self.profile:
            argv += ["--profile", self.profile]
        if self.region:
            argv += ["--region", self.region]
        out = subprocess.run(argv, capture_output=True, text=True, timeout=60)
        if out.returncode != 0:
            raise RuntimeError((out.stderr or out.stdout).strip().splitlines()[-1:][0]
                               if (out.stderr or out.stdout).strip() else f"aws exited {out.returncode}")
        return json.loads(out.stdout or "{}")

    def identity(self) -> dict:
        return self._run("sts", "get-caller-identity")

    def inventory(self) -> dict:
        identity = self.identity()
        regions = [r["RegionName"] for r in self._run("ec2", "describe-regions")["Regions"]]
        return {"account": identity["Account"], "arn": identity["Arn"], "regions": sorted(regions)}
