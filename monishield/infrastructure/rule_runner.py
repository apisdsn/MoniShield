"""Tries a log format rule in a process of its own (RuleRunner port). The pattern comes from a model, so it is compiled and run
where it can be stopped: after TIMEOUT seconds the process is killed. The child gets no environment of the server (no secrets);
the lines and the rule go in through standard input and only the result comes back."""
import json, os, subprocess, sys

from monishield.domain import timezone
from monishield.domain.ai import AiError

TIMEOUT = 5.0
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


class RuleRunner:
    def __init__(self, timeout=TIMEOUT): self.timeout = timeout

    def run(self, table, lines):
        """-> domain/ai_suggest.evaluate(table, lines). AiError('slow_pattern') when it takes too long, AiError('error') when it fails."""
        job = json.dumps(dict(rule=table, lines=lines, offset=timezone.current().minutes))
        env = {k: v for k, v in os.environ.items() if k in ('PATH', 'SYSTEMROOT', 'LANG', 'LC_ALL')}
        env['PYTHONPATH'] = ROOT
        try: r = subprocess.run([sys.executable, '-P', '-m', 'monishield.infrastructure.rule_runner'], input=job.encode(), capture_output=True, env=env, timeout=self.timeout)
        except subprocess.TimeoutExpired: raise AiError('slow_pattern') from None
        if r.returncode == -24: raise AiError('slow_pattern')   # SIGXCPU: the processor limit
        try: return json.loads(r.stdout)
        except ValueError: raise AiError('error') from None


def main():
    try:
        import resource
        resource.setrlimit(resource.RLIMIT_CPU, (int(TIMEOUT) + 1, int(TIMEOUT) + 2))
        resource.setrlimit(resource.RLIMIT_AS, (1024**3, 1024**3))   # a huge repeat count must not take the server's memory
    except (ImportError, ValueError, OSError): pass   # not available on this system: the time limit of the parent still applies
    from monishield.domain import ai_suggest
    job = json.loads(sys.stdin.buffer.read())
    timezone.use(timezone.Zone(job['offset']))
    sys.stdout.write(json.dumps(ai_suggest.evaluate(job['rule'], job['lines'])))


if __name__ == '__main__': main()
