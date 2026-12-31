{{/* Names and labels shared by every object in the chart. */}}

{{/* The release's base name, used as the prefix of every object. */}}
{{- define "classifier.fullname" -}}
{{- .Release.Name | trunc 40 | trimSuffix "-" -}}
{{- end -}}

{{/* Labels on every object. */}}
{{- define "classifier.labels" -}}
app.kubernetes.io/name: cnn-image-classifier
app.kubernetes.io/instance: {{ .Release.Name }}
app.kubernetes.io/managed-by: {{ .Release.Service }}
helm.sh/chart: {{ printf "%s-%s" .Chart.Name .Chart.Version }}
{{- end -}}

{{/* The subset of labels that selects the classifier's pod. */}}
{{- define "classifier.selector" -}}
app.kubernetes.io/name: cnn-image-classifier
app.kubernetes.io/instance: {{ .Release.Name }}
{{- end -}}

{{/* The TLS Secret: cert-manager's, or one supplied under the same name. */}}
{{- define "classifier.tlsSecret" -}}
{{- include "classifier.fullname" . }}-tls
{{- end -}}

{{/* An image reference from one of .Values.images. */}}
{{- define "classifier.image" -}}
{{- printf "%s:%s" .repository .tag -}}
{{- end -}}

{{/* A hardened container security context for user uid: non-root, read-only root, no privileges or capabilities. */}}
{{- define "classifier.containerSecurity" -}}
allowPrivilegeEscalation: false
readOnlyRootFilesystem: true
runAsNonRoot: true
runAsUser: {{ . }}
runAsGroup: {{ . }}
capabilities:
  drop: ["ALL"]
seccompProfile:
  type: RuntimeDefault
{{- end -}}

{{/* The API's health check, run inside its container: it listens on loopback, out of the kubelet's reach. */}}
{{- define "classifier.apiHealth" -}}
command:
  - python
  - -c
  - "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/health', timeout=4)"
{{- end -}}

{{/* oauth2-proxy's health check: its metrics, over HTTPS on the pod's address. */}}
{{- define "classifier.proxyHealth" -}}
path: /metrics
port: proxy-metrics
scheme: HTTPS
{{- end -}}
