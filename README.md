# Result Publishing App: Kubernetes CI/CD with GitOps

A `git push` to `main` reaches the running Kubernetes cluster with no manual step. GitHub Actions tests the code, SonarQube checks it, DockerHub stores the images, and Argo CD deploys whatever the GitOps repo says.

Capstone project for **Mastering DevOps, Batch 13**, by **Joyanta Sarker Joy**. The app code started as a fork of [roy35-909/3-tire-app](https://github.com/roy35-909/3-tire-app). The deployment files live in a second repo, [JsJoyBitopibd/result-app-gitops](https://github.com/JsJoyBitopibd/result-app-gitops).

## Architecture

```mermaid
flowchart LR
    subgraph ec2["AWS EC2 m7i-flex.large · Ubuntu · kubeadm single node"]
        sonar["SonarQube<br/>Docker Compose, :9000"]
        argo["Argo CD<br/>UI :30443"]
        subgraph ns["namespace result-app"]
            fe["frontend<br/>nginx + React<br/>NodePort 30080"] --> be["backend<br/>Django + gunicorn<br/>:8000"]
            be --> pg[("postgres-0<br/>StatefulSet + PVC")]
            be --> rd[("redis-0<br/>StatefulSet + PVC")]
        end
    end

    dev["Developer"] -->|git push| app["GitHub<br/>3-tire-app"]
    app --> ci["GitHub Actions<br/>ci.yml"]
    ci -->|scan + Quality Gate| sonar
    ci -->|push images tagged with commit| hub["DockerHub"]
    ci -->|commit new image tag| gitops["GitHub<br/>result-app-gitops"]
    gitops -->|checked every 60 s| argo
    argo -->|sync · prune · self-heal| ns
    hub -.->|image pull| ns
    user["Browser"] -->|http :30080| fe
```

| Tier | Folder | Runs as | Tech |
|---|---|---|---|
| Presentation | `frontend/` | Deployment + NodePort Service | React (Vite) served by nginx; nginx forwards `/api/` and `/admin/` to the backend |
| Application | `backend/` | Deployment + ClusterIP Service | Django REST Framework on gunicorn |
| Data | images | StatefulSets + headless Services + PVCs | PostgreSQL 16, Redis 7 with AOF persistence |

The backend finds the data tier by Service DNS name (`postgres.result-app.svc.cluster.local`, `redis.result-app.svc.cluster.local`). An init container runs the database migrations and creates the teacher account before the backend starts. The backend only receives traffic once `/api/health/` can reach both PostgreSQL and Redis.

## Access

| What | Address |
|---|---|
| App | http://13.55.237.11:30080 |
| Health check (database + Redis) | http://13.55.237.11:30080/api/health/ |
| Argo CD | https://13.55.237.11:30443 (self-signed certificate) |
| SonarQube | http://13.55.237.11:9000 |

Teacher login: user `teacher`. The password is in the Kubernetes Secret, never in Git.

The EC2 instance is stopped or deleted after grading, so these addresses may not answer.

## How a change reaches production

1. A push to `main` starts `.github/workflows/ci.yml`. Changes to `*.md`, `docs/` and `sonarqube/` do not start it.
2. **Test backend** and **Test frontend** run side by side. The backend job runs the Django tests against real PostgreSQL and Redis containers and saves a coverage report. The frontend job builds the production bundle.
3. **SonarQube scan + Quality Gate** scans both parts and waits for the gate. The gate, "Result App Gate", fails when the Security or Reliability rating of the overall code is worse than A. A failed gate fails the job, and every job after it is skipped.
4. **Build and publish images** pushes `joyantasarkerjoy/result-backend:<commit>` and `joyantasarkerjoy/result-frontend:<commit>`, where `<commit>` is the first 7 characters of the Git commit.
5. **Update image tags in the GitOps repo** runs `kustomize edit set image` and commits the new tag to `result-app-gitops` as `github-actions[bot]`.
6. Argo CD sees the new commit within about 1 to 2 minutes and syncs. Kubernetes replaces the pods one by one, and old pods stop only after the new ones pass their readiness check.

CI has no cluster credentials and never runs `kubectl`. The only way to change what runs is a commit in the GitOps repo.

## Deploy it

### 1. Docker Compose (one machine)

```bash
cp backend/.env.example .env     # then set your own passwords and secret key
docker compose up -d --build
```

Open http://localhost:3000. The health check is at http://localhost:8000/api/health/.

### 2. Kubernetes with Argo CD

You need a cluster with a default StorageClass (this project used `local-path-provisioner`) and Argo CD installed in the `argocd` namespace. Then, from the `result-app-gitops` repo:

```bash
# 1. The Secret, from a copy of secret.example.env kept OUTSIDE Git
kubectl create namespace result-app
kubectl create secret generic result-app-secrets -n result-app \
  --from-env-file=$HOME/secrets/result-app.env

# 2. The Argo CD Application: the last kubectl apply you run by hand
kubectl apply -f argocd/result-app.yaml
```

Argo CD then creates the ConfigMaps, StatefulSets, Deployments and Services. Before you start, change `DJANGO_CSRF_TRUSTED_ORIGINS` in `apps/result-app/configmap.yaml` to your own address.

### 3. SonarQube and the CI secrets

1. On the host, set `vm.max_map_count=524288` and `fs.file-max=131072`. Then run `cd sonarqube && echo "SONAR_DB_PASSWORD=$(openssl rand -hex 16)" > .env && docker compose up -d`.
2. In SonarQube, create the projects `result-backend` and `result-frontend`, set the Quality Gate, and generate a token.
3. In GitHub, add the repository secrets below.

| Secret | Used for |
|---|---|
| `SONAR_HOST_URL`, `SONAR_TOKEN` | Scanning and waiting for the Quality Gate |
| `DOCKERHUB_TOKEN` | Pushing images; the DockerHub user name is public and set in `ci.yml` |
| `GITOPS_TOKEN` | Fine-grained token with Contents read/write on `result-app-gitops` only |

## Secrets

| Secret | Where it lives |
|---|---|
| Django secret key, database password, teacher password | Kubernetes Secret `result-app-secrets`, created by hand from a git-ignored file |
| SonarQube token, DockerHub token, GitOps token | GitHub Actions repository secrets |
| SonarQube database password | `sonarqube/.env` on the server (git-ignored) |
| Argo CD admin password | `argocd-initial-admin-secret` inside the cluster |

`.gitignore` blocks every `*.env` file in both repos. `backend/config/settings.py` has no default database password, so a missing variable fails loudly instead of using a known password.

## Roll back

Revert the GitOps commit that deployed the bad version:

```bash
cd result-app-gitops
git pull
git revert --no-edit HEAD
git push
```

Argo CD deploys the previous tag at its next check. Nothing is rebuilt, because the old images are still on DockerHub. The Rollback button in Argo CD stays blocked while auto-sync is on, because Git decides what runs.

Tested on 6 Dec 2026: version v2 (`0c47712`) went back to `e082712` with revert commit `4eb70cb`. Argo CD synced it about a minute after the push, and PostgreSQL and Redis were not restarted.

## Quality Gate test

CI run #6 put back a hard-coded default database password in `settings.py`. SonarQube rule `python:S2068` flagged it, the Security rating dropped to C, and the gate failed. Building and publishing the images were skipped, so no image tag `9d69718` exists on DockerHub and the cluster kept the last good version.

Two earlier attempts (`db_password = "..."` and a `"PASSWORD": "..."` dictionary in a new file) were not flagged and went through. Test a gate with a change you know it should catch.

## Submission map

| Brief asks for | Where it is |
|---|---|
| Docker Compose configuration | [`docker-compose.yml`](docker-compose.yml) |
| Kubernetes manifests | [`result-app-gitops/apps/result-app/`](https://github.com/JsJoyBitopibd/result-app-gitops/tree/main/apps/result-app) |
| CI pipeline configuration | [`.github/workflows/ci.yml`](.github/workflows/ci.yml) |
| SonarQube configuration | [`sonarqube/docker-compose.yml`](sonarqube/docker-compose.yml), [`backend/sonar-project.properties`](backend/sonar-project.properties), [`frontend/sonar-project.properties`](frontend/sonar-project.properties) |
| Argo CD Application manifest | [`result-app-gitops/argocd/result-app.yaml`](https://github.com/JsJoyBitopibd/result-app-gitops/blob/main/argocd/result-app.yaml) |
| Evidence (screenshots, credentials redacted) | The assignment book (PDF) |

## The app

- **Students** enter a Student ID and see their result, with no login.
- **Teachers** log in and upload a CSV of results. A row with the same `student_id` and `subject` is updated.
- **Redis cache**: each lookup is cached for `RESULT_CACHE_TTL` seconds (300 by default). An upload clears the cache for the students it changed. The page shows *served from cache* or *served from database*.

CSV format (see [`backend/sample_results.csv`](backend/sample_results.csv)):

```csv
student_id,student_name,subject,marks,grade
STU001,Alice Rahman,Mathematics,92,A+
```

| Method | Path | Auth | Purpose |
|---|---|---|---|
| GET | `/api/health/` | none | Database and Redis health |
| POST | `/api/auth/login/` | none | `{username, password}` returns `{token}` |
| POST | `/api/results/upload/` | `Token <token>` | Multipart field `file` (CSV) |
| GET | `/api/results/<student_id>/` | none | Result lookup, cached |

## Repo layout

```
3-tire-app/
├── .github/workflows/ci.yml    CI: test, scan, build, publish, update GitOps
├── backend/                    Django API, Dockerfile, tests, sonar-project.properties
├── frontend/                   React app, nginx template, Dockerfile, sonar-project.properties
├── sonarqube/                  SonarQube + its PostgreSQL (Docker Compose)
└── docker-compose.yml          Whole app on one machine
```
