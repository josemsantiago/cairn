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
