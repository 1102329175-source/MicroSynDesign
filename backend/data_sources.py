"""Official metadata providers. Candidate acquisitions have a separate write path."""

import asyncio
from dataclasses import dataclass
from hashlib import sha256
import json
import re
from time import monotonic
from urllib.parse import quote

import httpx


@dataclass(frozen=True)
class RequestSpec:
    origin: str
    path: str
    params: tuple = ()

    @property
    def url(self):
        return str(httpx.URL(self.origin + self.path, params=self.params))


class Provider:
    interval = 0.35

    def search(self, term, page=1):
        raise NotImplementedError

    def fetch(self, identity):
        raise NotImplementedError

    def normalize(self, payload):
        raise NotImplementedError

    def validate(self, records):
        if not all(row.get("source_record_id") and row.get("name") and row.get("url") for row in records):
            raise ValueError("Invalid source metadata")
        return list({row["source_record_id"]: row for row in records[:25]}.values())

    def get_source_metadata(self):
        return {"provider": self.key, "terms_url": self.terms, "licence": self.licence}


def require_pattern(value, pattern):
    if not re.fullmatch(pattern, value):
        raise ValueError("Provider query does not identify a supported metadata record")
    return quote(value, safe="")


class BacDive(Provider):
    key = "bacdive"
    origin = "https://api.bacdive.dsmz.de"
    terms = "https://bacdive.dsmz.de/about"
    licence = "CC BY 4.0"

    @staticmethod
    def pagination(page):
        if page < 1:
            raise ValueError("Provider pages are numbered from one")
        return () if page == 1 else (("page", page - 1),)

    def search(self, term, page=1):
        query = require_pattern(term, r"[A-Z][a-z]+ [a-z]+")
        return RequestSpec(self.origin, "/v2/taxon/" + query.replace("%20", "/"), self.pagination(page))

    def by_collection(self, accession, page=1):
        query = require_pattern(accession, r"[A-Z]{2,10} [A-Z0-9-]{1,30}")
        return RequestSpec(self.origin, "/v2/culturecollectionno/" + query, self.pagination(page))

    def fetch(self, identity):
        return RequestSpec(self.origin, "/v2/fetch/" + require_pattern(identity, r"[0-9]{1,10}"))

    def normalize(self, payload):
        entries = payload["results"]
        if isinstance(entries, list):
            return [{"source_record_id": str(int(identity)), "name": f"BacDive {int(identity)}",
                     "url": f"https://bacdive.dsmz.de/strain/{int(identity)}", "level": "search_index"}
                    for identity in entries[:25]]
        result = []
        for row in entries.values():
            general = row["General"]
            taxonomy = row["Name and taxonomic classification"]
            identity = int(general["BacDive-ID"])
            dsm = general.get("DSM-Number")
            result.append({
                "source_record_id": str(identity), "name": taxonomy["species"], "url": f"https://bacdive.dsmz.de/strain/{identity}",
                "designation": taxonomy.get("strain designation"), "level": "strain_identity",
                "accession": f"DSM {int(dsm)}" if dsm else None, "source_version": general.get("doi"),
            })
        return result


class NCBI(Provider):
    key = "ncbi"
    origin = "https://api.ncbi.nlm.nih.gov"
    terms = "https://www.ncbi.nlm.nih.gov/home/about/policies/"
    licence = "NCBI public metadata; source-specific terms apply"

    def search(self, term, page=1):
        if page != 1:
            raise ValueError("Taxonomy report accepts a bounded set of exact IDs")
        return RequestSpec(self.origin, "/datasets/v2/taxonomy/taxon/" + require_pattern(term, r"[0-9]{1,12}") + "/dataset_report")

    def fetch(self, identity):
        accession = require_pattern(identity, r"GC[AF]_[0-9]{9}\.[0-9]+")
        return RequestSpec(self.origin, "/datasets/v2/genome/accession/" + accession + "/dataset_report")

    def normalize(self, payload):
        records = []
        for report in payload["reports"]:
            if taxon := report.get("taxonomy"):
                tax_id = int(taxon["tax_id"])
                records.append({"source_record_id": str(tax_id), "name": taxon["current_scientific_name"]["name"],
                                "url": f"https://www.ncbi.nlm.nih.gov/Taxonomy/Browser/wwwtax.cgi?id={tax_id}",
                                "level": "taxonomy", "rank": taxon.get("rank")})
            else:
                accession = report["accession"]
                require_pattern(accession, r"GC[AF]_[0-9]{9}\.[0-9]+")
                organism = report["organism"]
                records.append({"source_record_id": accession, "name": organism["organism_name"],
                                "url": f"https://www.ncbi.nlm.nih.gov/datasets/genome/{accession}/",
                                "level": "assembly_metadata", "organism_tax_id": organism.get("tax_id"),
                                "designation": organism.get("infraspecific_names", {}).get("strain"),
                                "assembly_level": report.get("assembly_info", {}).get("assembly_level")})
        return records


class EuropePMC(Provider):
    key = "europepmc"
    origin = "https://www.ebi.ac.uk"
    terms = "https://europepmc.org/RestfulWebService"
    licence = "Bibliographic metadata; article-specific rights"

    def search(self, term, page=1):
        require_pattern(term, r"[A-Z]{2,10} [A-Z0-9-]{1,30}")
        if page != 1:
            raise ValueError("The focused bibliography lookup provides its first page")
        return RequestSpec(self.origin, "/europepmc/webservices/rest/search", (
            ("query", f'TITLE_ABS:"{term}"'), ("format", "json"), ("resultType", "lite"), ("pageSize", 5),
        ))

    def fetch(self, identity):
        require_pattern(identity, r"[0-9]{1,12}")
        return RequestSpec(self.origin, "/europepmc/webservices/rest/search", (
            ("query", f"EXT_ID:{identity} AND SRC:MED"), ("format", "json"), ("resultType", "lite"), ("pageSize", 1),
        ))

    def normalize(self, payload):
        return [{"source_record_id": row["pmid"], "name": row["title"], "level": "bibliography_candidate",
                 "url": f"https://pubmed.ncbi.nlm.nih.gov/{row['pmid']}/", "doi": row.get("doi")}
                for row in payload["resultList"]["result"] if str(row.get("pmid", "")).isdigit() and row.get("title")]


PROVIDERS = {provider.key: provider for provider in (BacDive(), NCBI(), EuropePMC())}
MAX_RESPONSE = 384 * 1024


class AcquisitionService:
    def __init__(self, catalogue, http):
        self.catalogue = catalogue
        self.http = http
        self.cache = {}
        self.locks = {key: asyncio.Lock() for key in PROVIDERS}
        self.last_request = dict.fromkeys(PROVIDERS, 0.0)

    async def fetch(self, provider, spec, project_id, task_id):
        key = (provider.key, spec.url)
        request_key = sha256(spec.url.encode()).hexdigest()
        async with self.locks[provider.key]:
            cached = self.cache.get(key)
            if cached and monotonic() - cached[0] < 300:
                _, code, raw, records = cached
                return self.catalogue.log_acquisition(project_id, task_id, provider.key, spec.url, request_key,
                                                      records, status="cache", raw=raw, http_status=code)
            status, code, raw, records, issue = "failed", None, None, [], None
            for attempt in range(2):
                await asyncio.sleep(max(0, provider.interval - (monotonic() - self.last_request[provider.key])))
                self.last_request[provider.key] = monotonic()
                try:
                    code, raw = await self.download(spec.url)
                    if code != 200:
                        issue = "http_status"
                        if code not in {429, 502, 503, 504}:
                            break
                    else:
                        records = provider.validate(provider.normalize(json.loads(raw)))
                        status, issue = "candidate", None
                        if len(self.cache) >= 64:
                            self.cache.pop(next(iter(self.cache)))
                        self.cache[key] = (monotonic(), code, raw, records)
                        break
                except (TimeoutError, httpx.TimeoutException):
                    issue = "timeout"
                except httpx.HTTPError:
                    issue = "network"
                except (KeyError, ValueError, TypeError, AttributeError, RecursionError):
                    issue = "invalid_or_oversize"
                    break
                if attempt == 0:
                    await asyncio.sleep(0.6)
        return self.catalogue.log_acquisition(project_id, task_id, provider.key, spec.url, request_key,
                                              records, status=status, raw=raw if code == 200 else None,
                                              http_status=code, issue=issue)

    async def download(self, url):
        async with asyncio.timeout(7), self.http.stream("GET", url, follow_redirects=False, timeout=5.5) as response:
            if response.status_code != 200:
                return response.status_code, None
            body = bytearray()
            async for part in response.aiter_bytes():
                if len(body) + len(part) > MAX_RESPONSE:
                    raise ValueError("Source response exceeds metadata budget")
                body.extend(part)
            return response.status_code, bytes(body)
