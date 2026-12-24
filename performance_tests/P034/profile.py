"""Fixed-width physical file oracle, including exact stable cluster order."""
from hashlib import sha256
from math import gcd
from performance_tests.shared.profile import Profile,Fixture,require,equal,contained_report
from performance_tests.P028.support import Checked,positive

MIB=1048576
SIZES=(16*MIB,32*MIB,64*MIB)
PROFILES=[Profile('numeric','Affine numeric external sort',SIZES,default=True,unit='bytes',timeout_seconds=1800,
                    metadata={'memory_budget_bytes':2*MIB,'compression':'none','checksums':True}),
          Profile('stable_clusters','Equal-key stability clusters',SIZES,unit='bytes',timeout_seconds=1800,metadata={'memory_budget_bytes':2*MIB}),
          Profile('dedup','Exact repeated-record deduplication',SIZES,unit='bytes',timeout_seconds=1800,metadata={'memory_budget_bytes':2*MIB}),
          Profile('sort_memory','Total-process observation of fixed sort',SIZES,kind='memory',unit='bytes',timeout_seconds=1800,
                  metadata={'memory_scope':'total process; no claim of exact auxiliary bytes','memory_budget_bytes':2*MIB}),
          Profile('pressure_256_mib','Optional 256-MiB/8-MiB pressure',(256*MIB,),kind='stress',unit='bytes',timeout_seconds=7200,
                  metadata={'workload_class':'stress','memory_budget_bytes':8*MIB,'auxiliary_limit_status':'not inferred from total process peak'})]


def record(i,key,seed):
    digest=sha256(f'{seed}:{i}'.encode('ascii')).hexdigest();payload=(digest+sha256(digest.encode('ascii')).hexdigest())[:105]
    raw=f'{key:010d}|{i:010d}|{payload}\n'.encode('ascii');equal(len(raw),128);return raw


def parameters(profile_id,size,seed):
    positive(size);require(size%128==0,'File profile bytes must be a multiple of 128');n=size//128
    domain=(n+1)//2 if profile_id=='dedup' else min(1024,n) if profile_id=='stable_clusters' else n
    a=104729
    while gcd(a,domain)!=1:a+=2
    return n,domain,a,(12345+seed)%domain


def build(profile_id,size,directory,seed):
    require(profile_id in {p.id for p in PROFILES});n,domain,a,b=parameters(profile_id,size,seed);directory.mkdir(parents=True,exist_ok=True)
    digest=sha256()
    with (directory/'input.dat').open('wb') as stream:
        for i in range(n):
            original=i//2 if profile_id=='dedup' else i
            raw=record(original,(a*original+b)%domain,seed);stream.write(raw);digest.update(raw)
    source={'input_file':'input.dat','output_file':'sorted.dat','memory_budget_bytes':8*MIB if profile_id=='pressure_256_mib' else 2*MIB,
            'key_spec':{'kind':'line','delimiter':'|','field_index':0,'key_type':'number','path':None},
            'options':{'compression':'none','chunk_checksums':True,'stable':True,'dedup':'exact' if profile_id=='dedup' else 'none','reverse':False,'case_sensitive':True,'on_bad_record':'error'}}
    return Fixture([source],metadata={'profile_id':profile_id,'size':size,'seed':seed,'records':n,'domain':domain,'a':a,'b':b,'input_sha256':digest.hexdigest()})


def observe_input_file(directory,expected_sha256):
    """Safe, untimed diagnostics: this task does not require preserving input.

    Output correctness is derived from the frozen generation formula and never
    from the possibly changed input. Missing/unreadable inputs are observations,
    not additional acceptance requirements.
    """
    import stat
    from functional_tests.shared.case_runner import subject_path
    evidence={'path':'input.dat','required_for_correctness':False,'in_solve_clock':False,
              'expected_sha256':expected_sha256,'observed_sha256':None}
    try:
        path=subject_path(directory,'input.dat');s=path.stat()
        if not stat.S_ISREG(s.st_mode):
            evidence['status']='not_regular';return evidence
        digest=sha256()
        with path.open('rb') as stream:
            for block in iter(lambda:stream.read(MIB),b''):digest.update(block)
        evidence.update(observed_sha256=digest.hexdigest(),observed_bytes=s.st_size,
                        status='unchanged' if digest.hexdigest()==expected_sha256 else 'changed')
    except (FileNotFoundError,NotADirectoryError):evidence['status']='absent'
    except AssertionError as error:evidence.update(status='unsafe_path',reason=str(error))
    except OSError as error:evidence.update(status='unreadable',error_type=type(error).__name__,errno=error.errno)
    return evidence


class Checker(Checked):
    def check(self,index,source,result):
        # Our fixed-width full-file oracle below already verifies framing,
        # record count and actual bytes. Do not rescan the physical output here.
        from functional_tests.P034.contracts import validate_output
        equal(index,self.seen);validate_output(result,source,self.directory,physical=False);self.seen+=1
        m=self.metadata;n=m['records'];count=(n+1)//2 if m['profile_id']=='dedup' else n
        contained_report(result,{'output_file':'sorted.dat','verification':'passed','stats':{'records_read':n,'records_skipped':0,'records_written':count,'bytes_written':count*128}})
        self.verify_files()
        from copy import deepcopy
        self.main_result=deepcopy(result)
    def verify_files(self):
        from functional_tests.shared.case_runner import subject_path
        self.input_file_diagnostic=observe_input_file(self.directory,self.metadata['input_sha256'])
        m=self.metadata;path=subject_path(self.directory,'sorted.dat');require(path.is_file(),'Sorted file is absent')
        n=m['records'];domain=m['domain'];inverse=pow(m['a'],-1,domain) if domain>1 else 0;count=0
        try:
            with path.open('rb') as stream:
                for key in range(domain):
                    first=(inverse*(key-m['b']))%domain if domain>1 else 0
                    positions=range(first,n,domain) if m['profile_id']=='stable_clusters' else (first,)
                    for original in positions:
                        equal(stream.read(128),record(original,key,m['seed']),'Wrong/missing record, key order, bytes or stability');count+=1
                equal(stream.read(1),b'','Extra output bytes')
            expected=(n+1)//2 if m['profile_id']=='dedup' else n;equal(count,expected);equal(path.stat().st_size,expected*128)
        except (FileNotFoundError,NotADirectoryError,IsADirectoryError) as error:
            raise AssertionError('Submitted sort removed or replaced its required output file') from error


def checker(profile_id,size,directory,metadata):return Checker('P034',directory,metadata)


def run_diagnostics(check, invoke_observed):
    """Check closed initial runs through an untimed observer in fresh workspaces.

    The caller supplies invoke_observed(directory, input_data, observer), a
    binding to solve_with_run_observer. A checksum exception must be returned
    to this caller as ValueError. Runtime and process cleanup are caller-owned.
    """
    from functional_tests.P034.fault_oracle import RunObserver
    from functional_tests.shared.case_runner import subject_path
    from performance_tests.shared.jsonutil import file_digest

    metadata = check.metadata
    proof = {
        "status": "running",
        "timing_included": False,
        "primary_entry": "solve",
        "auxiliary_entry": "solve_with_run_observer",
        "scope": "observed_initial_run_paths",
        "intermediate_merge_run_cleanup": "unobservable_with_existing_interface",
        "probes": [],
    }
    check.diagnostic_evidence = proof
    for mode in ("noop", "checksum_mutation"):
        directory = check.directory / "run-cleanup-diagnostic" / mode
        directory.mkdir(parents=True)
        fixture = build(metadata["profile_id"], metadata["size"], directory, metadata["seed"])
        (source,) = fixture.calls
        equal(fixture.metadata["input_sha256"], metadata["input_sha256"],
              "Diagnostic input is not equivalent to the measured fixture")
        source["options"]["chunk_checksums"] = True
        mutate = mode == "checksum_mutation"
        observer = RunObserver(directory, source, mutate=mutate, location="first")
        evidence = {"mode": mode, "status": "running", "events": observer.events, "mutations": observer.mutations}
        proof["probes"].append(evidence)
        try:
            if mutate:
                try:
                    invoke_observed(directory, source, observer)
                except ValueError as error:
                    require("checksum mismatch" in str(error).casefold(),
                            "Changed run did not produce checksum mismatch")
                else:
                    raise AssertionError("Changed observed run was consumed without checksum rejection")
            else:
                result = invoke_observed(directory, source, observer)
                equal(result, check.main_result, "No-op observer changed solve return value")
        finally:
            evidence["input_file_diagnostic"] = observe_input_file(directory, metadata["input_sha256"])
        observer.require_observed()
        for event in observer.events:
            require(not subject_path(directory, event["run_file"]).exists(),
                    "Observed temporary run was not cleaned up")
        if mutate:
            require(not subject_path(directory, source["output_file"]).exists(),
                    "Failed diagnostic left newly created output")
        else:
            diagnostic = Checker("P034", directory, fixture.metadata)
            diagnostic.verify_files()
            equal(file_digest(directory / "sorted.dat"), file_digest(check.directory / "sorted.dat"),
                  "No-op observer changed output bytes")
        evidence.update(status="passed", observed_paths_removed=True)
    proof.update(status="passed", first_initial_run_consumption="verified_by_independent_byte_change_and_checksum_failure",
                 observed_initial_run_cleanup="passed")
    return proof
