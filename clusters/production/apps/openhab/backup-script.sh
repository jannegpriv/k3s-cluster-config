#!/bin/sh
set -o pipefail
set -u
export PS4='+ $(date "+%Y-%m-%dT%H:%M:%S%z") [${BASH_SOURCE}:${LINENO}] '

log() {
  echo "[$(date '+%Y-%m-%dT%H:%M:%S%z')] $*"
  # flush output
  sync
}

log "Running backup script version $(date '+%Y-%m-%dT%H:%M')"
sync

trap 'log "ERROR: Script failed at line $LINENO with exit code $?"' ERR

# NAS details
NAS_USER="jannenasadm"
NAS_HOST="192.168.50.25"
NAS_PATH="/volume1/k3s_backups/openhab"

log "[STEP] Detecting OpenHAB pod..."
OPENHAB_POD=$(kubectl get pods -n openhab -l app=openhab-production -o jsonpath='{.items[0].metadata.name}' 2>/dev/null)
if [ -z "$OPENHAB_POD" ]; then
    log "Error: Could not find OpenHAB pod"
    exit 1
fi
log "Found OpenHAB pod: ${OPENHAB_POD}"

log "[STEP] Cleaning up old backups in pod (older than 5 days)..."
kubectl exec -n openhab ${OPENHAB_POD} -- find /openhab/userdata/backup -name "openhab-backup-*.zip" -type f -mtime +5 -delete || log "Warning: Cleanup of old backups in pod failed"

log "[STEP] Retrieving NAS password from environment..."
NAS_PASS="${NAS_PASSWORD}"

TODAY=$(date '+%y_%m_%d')
if kubectl exec -n openhab ${OPENHAB_POD} -- ls /openhab/userdata/backup/openhab-backup-${TODAY}-*.zip 1>/dev/null 2>&1; then
  log "A backup for today already exists. Skipping creation."
else
  log "[STEP] Creating backup in OpenHAB pod..."
  kubectl exec -n openhab ${OPENHAB_POD} -- /openhab/runtime/bin/backup --full || {
    log "Error: Backup failed (exit code $?)";
    exit 1;
  }
fi

log "[STEP] Creating temporary directory for transfer..."
TMP_DIR=$(mktemp -d)
log "Created temporary directory: ${TMP_DIR}"

log "[STEP] Finding latest backup file in pod..."
LATEST_BACKUP=$(kubectl exec -n openhab ${OPENHAB_POD} -- bash -c 'ls -t /openhab/userdata/backup/openhab-backup-*.zip | head -1')
if [ -z "${LATEST_BACKUP}" ]; then
    log "Error: No backup file found in pod"
    rm -rf "${TMP_DIR}"
    exit 1
fi
log "Found backup file: ${LATEST_BACKUP}"

log "[STEP] Copying backup from pod to local temp dir..."
BACKUP_NAME=$(basename "${LATEST_BACKUP}")
log "Debug: LATEST_BACKUP=${LATEST_BACKUP}"
log "Debug: BACKUP_NAME=${BACKUP_NAME}"
log "Debug: Copying from openhab/${OPENHAB_POD}:${LATEST_BACKUP} to ${TMP_DIR}/${BACKUP_NAME}"

# Get expected file size from pod for verification
EXPECTED_SIZE=$(kubectl exec -n openhab ${OPENHAB_POD} -- stat -c%s "${LATEST_BACKUP}" 2>/dev/null || echo "0")
log "Debug: Expected file size: ${EXPECTED_SIZE} bytes"

# Retry loop for kubectl cp (known to fail on large files)
MAX_RETRIES=3
RETRY_DELAY=10
COPY_SUCCESS=false

for attempt in $(seq 1 $MAX_RETRIES); do
    log "Attempt ${attempt}/${MAX_RETRIES}: Copying backup file..."
    rm -f "${TMP_DIR}/${BACKUP_NAME}" 2>/dev/null || true

    if timeout 300 kubectl cp "openhab/${OPENHAB_POD}:${LATEST_BACKUP}" "${TMP_DIR}/${BACKUP_NAME}" 2>&1; then
        # Verify file was copied completely
        if [ -f "${TMP_DIR}/${BACKUP_NAME}" ]; then
            ACTUAL_SIZE=$(stat -c%s "${TMP_DIR}/${BACKUP_NAME}" 2>/dev/null || echo "0")
            log "Debug: Copied file size: ${ACTUAL_SIZE} bytes"

            if [ "${ACTUAL_SIZE}" -gt 0 ] && [ "${ACTUAL_SIZE}" -eq "${EXPECTED_SIZE}" ]; then
                log "File copied successfully and size verified."
                COPY_SUCCESS=true
                break
            else
                log "Warning: File size mismatch (expected: ${EXPECTED_SIZE}, actual: ${ACTUAL_SIZE})"
            fi
        else
            log "Warning: File not found after copy"
        fi
    else
        log "Warning: kubectl cp command failed"
    fi

    if [ $attempt -lt $MAX_RETRIES ]; then
        log "Retrying in ${RETRY_DELAY} seconds..."
        sleep $RETRY_DELAY
    fi
done

if [ "$COPY_SUCCESS" != "true" ]; then
    log "Failed to copy backup from pod after ${MAX_RETRIES} attempts."
    rm -rf "${TMP_DIR}"
    exit 1
fi

log "Debug: Contents of ${TMP_DIR}:"
ls -la "${TMP_DIR}"

log "[STEP] Creating backup directory and cleaning up old backups on NAS..."
export SSHPASS="${NAS_PASS}"
# Add timeout and verbose output for SSH
if ! timeout 60 sshpass -e ssh -vvv -o StrictHostKeyChecking=no -p 4711 "${NAS_USER}@${NAS_HOST}" "mkdir -p '${NAS_PATH}' && find '${NAS_PATH}' -name 'openhab-backup-*.zip' -type f -mtime +5 -delete"; then
    log "Failed to create backup directory or cleanup old backups on NAS (exit code $?)"
    rm -rf "${TMP_DIR}"
    exit 1
fi

log "[STEP] Creating SSH config for port 4711..."
SSH_CONFIG_DIR="/root/.ssh"
SSH_CONFIG_FILE="${SSH_CONFIG_DIR}/config"
mkdir -p "${SSH_CONFIG_DIR}"
chmod 700 "${SSH_CONFIG_DIR}"
cat > "${SSH_CONFIG_FILE}" << EOF
Host ${NAS_HOST}
    Port 4711
EOF
log "Debug: Running command: chmod 600 \"${SSH_CONFIG_FILE}\""
chmod 600 "${SSH_CONFIG_FILE}"
log "Debug: SSH config created at ${SSH_CONFIG_FILE}"
ls -la "${SSH_CONFIG_FILE}"
cat "${SSH_CONFIG_FILE}"

log "[STEP] Copying backup to NAS via SCP..."
log "Debug: Using sshpass version: $(sshpass -V 2>&1)"
log "Debug: Command variables: TMP_DIR=${TMP_DIR}, BACKUP_NAME=${BACKUP_NAME}, NAS_USER=${NAS_USER}, NAS_HOST=${NAS_HOST}, NAS_PATH=${NAS_PATH}"
log "Debug: Full SCP command: sshpass -e scp -rv -O -o PreferredAuthentications=password -o PubkeyAuthentication=no -o StrictHostKeyChecking=no -F ${SSH_CONFIG_FILE} \"${TMP_DIR}/${BACKUP_NAME}\" ${NAS_USER}@${NAS_HOST}:${NAS_PATH}"
export SSHPASS="${NAS_PASS}"
SCP_LOG=$(mktemp)
if ! timeout 300 sshpass -e scp -rv -O -o PreferredAuthentications=password -o PubkeyAuthentication=no -o StrictHostKeyChecking=no -F "${SSH_CONFIG_FILE}" "${TMP_DIR}/${BACKUP_NAME}" ${NAS_USER}@${NAS_HOST}:${NAS_PATH} 2>&1 | tee "$SCP_LOG"; then
    log "Failed to copy backup to NAS (exit code $?). SCP output:"
    cat "$SCP_LOG"
    log "Debug: Testing SSH connection..."
    sshpass -e ssh -v -o PreferredAuthentications=password -o PubkeyAuthentication=no -o StrictHostKeyChecking=no -p 4711 "${NAS_USER}@${NAS_HOST}" "ls -la \"${NAS_PATH}\""
    rm -rf "${TMP_DIR}"
    rm -f "$SCP_LOG"
    exit 1
else
    log "Backup file successfully transferred to NAS. SCP output:"
    cat "$SCP_LOG"
fi
rm -f "$SCP_LOG"

# The scp exit status alone is not enough: on 2026-11-27 the NAS went away
# during the transfer and the job still ended as successful. Ask the NAS for
# the size of the file it holds and compare it with the size in the pod.
log "[STEP] Verifying backup on NAS..."
NAS_SIZE=$(timeout 60 sshpass -e ssh -o PreferredAuthentications=password -o PubkeyAuthentication=no -o StrictHostKeyChecking=no -p 4711 "${NAS_USER}@${NAS_HOST}" "stat -c%s '${NAS_PATH}/${BACKUP_NAME}'" 2>/dev/null | tr -d '[:space:]')
case "${NAS_SIZE}" in
    ''|*[!0-9]*)
        log "Error: Could not read the size of ${NAS_PATH}/${BACKUP_NAME} on NAS (got: '${NAS_SIZE}'). Backup is NOT on NAS."
        rm -rf "${TMP_DIR}"
        exit 1
        ;;
esac
if [ "${NAS_SIZE}" -ne "${EXPECTED_SIZE}" ]; then
    log "Error: Size mismatch on NAS (expected: ${EXPECTED_SIZE}, on NAS: ${NAS_SIZE}). Backup on NAS is incomplete."
    rm -rf "${TMP_DIR}"
    exit 1
fi
log "Verified NAS backup: ${BACKUP_NAME}; size=${NAS_SIZE} bytes"

log "Debug: Contents of ${TMP_DIR}:"
ls -la "${TMP_DIR}"
# Ensure all logs are flushed to Loki before pod exit to prevent missing final log lines
sync
sleep 5

log "[STEP] Cleaning up temporary directory..."
log "Debug: Running command: rm -rf \"${TMP_DIR}\""
rm -rf "${TMP_DIR}"

# Always clean up old backups in pod (keep only 5 most recent), even if NAS transfer fails
log "[STEP] Cleaning up old backups in pod (keep only 5 most recent)..."
log "Debug: Running command: kubectl exec -n openhab ${OPENHAB_POD} -- bash -c 'cd /openhab/userdata/backup && ls -t *.zip | tail -n +6 | xargs -r rm --'"
start_time=$(date +%s)
kubectl exec -n openhab ${OPENHAB_POD} -- bash -c 'cd /openhab/userdata/backup && ls -t *.zip | tail -n +6 | xargs -r rm --' || log "Warning: Post-backup cleanup in pod failed"
end_time=$(date +%s)
log "Debug: Command took $(($end_time - $start_time)) seconds to complete"

log "[STEP] Cleaning up old backups on NAS (keep only 5 most recent)..."
log "Debug: Running command: timeout 60 sshpass -e ssh -o StrictHostKeyChecking=no -p 4711 \"${NAS_USER}@${NAS_HOST}\" \"cd '${NAS_PATH}' && ls -t *.zip | tail -n +6 | xargs -r rm --\""
start_time=$(date +%s)
if ! timeout 60 sshpass -e ssh -o StrictHostKeyChecking=no -p 4711 "${NAS_USER}@${NAS_HOST}" "cd '${NAS_PATH}' && ls -t *.zip | tail -n +6 | xargs -r rm --"; then
    log "Warning: Failed to clean up old backups on NAS"
    # Don't exit with error as the backup was successful
fi

log "Backup successfully copied to NAS and verified: ${NAS_PATH}/${BACKUP_NAME}"
