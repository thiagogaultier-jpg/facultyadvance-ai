# Deploy — FacultyAdvance AI

## What this is

A working service shell, deployed before there is an application, so the deployment
pipeline is proven while it is cheap to fix. Every later deploy is a redeploy of
something that already runs.

Three endpoints:

- `GET /health` — liveness probe. App Runner and Lightsail both poll it.
- `GET /readiness` — what the container can actually see: whether the RIS export is
  mounted, how many DICOM instances are present, and whether `SIIM_API_KEY` is set.
  It reports the key's **presence only** and never returns, logs or echoes its value.
- `GET /api/portfolio/{faculty_id}` — the imaging evidence layer's first real output.

## Verified locally

Smoke-tested in the development environment before shipping, on **fastapi 0.165.0 and
uvicorn 0.55.0** — the versions pinned in `requirements.txt`, read from the running
environment rather than from memory:

```
GET /health                 200  {"status": "ok", ...}
GET /readiness              200  ris_export_present=True, dicom_instances=48
GET /api/portfolio/F06      200
GET /api/portfolio/ZZZ      404
```

`F06` (breast imaging, Multi-Mission Track, Clinical Portfolio required) returns 15,846
exams, 13,077 wRVU, 73.0% mammography, 19.4% complex, 3.8% nights and weekends, 80.3%
structured reporting, 85.0% BI-RADS, 966 peer reviews, median turnaround 52 minutes,
3,027 resident cases, 2,783 teaching attestations, 24 distinct residents and 17
teaching-file cases — matching the figures computed directly from the dataset.

The response also carries two fields that matter more than the numbers: the eight COM
Clinical Portfolio elements it cannot derive from imaging systems, and the one element
radiologists are excused from. The service declares its own limits.

## Layout

Place these at the repository root so the Docker build context is right:

```
Dockerfile
requirements.txt
.env.example
app/main.py
facultyadvance_data/          # the synthetic dataset
```

## Run it locally

```
pip install -r requirements.txt
uvicorn app.main:app --reload --port 8080
# http://localhost:8080/health
```

Or with Docker:

```
docker build -t facultyadvance .
docker run -p 8080:8080 --env-file .env facultyadvance
```

## Deploy to AWS

**Not tested from here — there are no AWS credentials in this workspace.** The files are
correct and the service runs; the AWS steps below are the route, not a transcript.

The container listens on **8080**, which is what App Runner and Lightsail Containers
expect by default. Either service gives you a managed HTTPS URL with no domain, no
certificate and no load balancer to configure — which matters, because an EC2 instance
on a bare public IP serves over HTTP and the browser will show a "not secure" warning
on the projector.

Pick the runtime version from the console dropdown rather than hand-writing it into an
`apprunner.yaml`; the container route above avoids the question entirely.

`SIIM_API_KEY` goes in as an environment variable in the service configuration, or in
Secrets Manager. It never goes in the image, the repository or a build argument.

**Stop rule: if the deploy passes one hour, abandon it.** A local demo plus the recorded
60–90 second video is worth more than a public URL bought with a feature.

## The SIIM daily reset

The SIIM server wipes everything uploaded at 3:00 AM US Eastern. Keep the deployed
service **read-only** against SIIM and run `siim_loader.py --upload` from a laptop on
demo morning. One command, visible output, under your control — rather than coupling the
demo to a cron job in a container.
