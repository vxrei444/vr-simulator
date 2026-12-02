// 担当: kazuya | Unity MonoBehaviour コールバック名 (Start/LateUpdate/OnDisable等) は変更しない。
using System;
using System.Collections.Generic;
using System.Globalization;
using System.IO;
using System.Text;
using UnityEngine;

/// <summary>
/// Head-direction proxy for looking at tagged evacuation signs.
/// Automatically follows EvacuationSessionManager's Start / Goal / Timeout events.
/// Uses an angular centre region plus Physics.Raycast line-of-sight check.
/// This is NOT eye tracking and does not test visual occlusion by smoke particles.
/// </summary>
public class kazuya_GazeObservationLogger : MonoBehaviour
{
    [Header("Scene references")]
    [SerializeField] private Camera headCamera; // OVRCameraRig/TrackingSpace/CenterEyeAnchor
    [SerializeField] private EvacuationSessionManager sessionManager;

    [Header("Target filtering")]
    [SerializeField] private string targetTag = "GazeTrackable";
    [SerializeField] private LayerMask lineOfSightMask = ~0;
    [SerializeField, Min(0.1f)] private float maxDistanceMeters = 25f;
    [SerializeField, Range(1f, 45f)] private float centreAngleDegrees = 12f;
    [SerializeField, Min(0.1f)] private float requiredContinuousSeconds = 3f;
    [SerializeField] private bool debugEvents = true;

    private kazuya_GazeTarget[] targets = Array.Empty<kazuya_GazeTarget>();
    private readonly RaycastHit[] kazuya_visibilityHits =
        new RaycastHit[32];

    private double kazuya_lastVisibleTime;
    private kazuya_GazeTarget currentTarget;
    private StreamWriter writer;
    // kazuya: keep all detected intervals separate from the legacy 3-second CSV.
    private StreamWriter kazuya_rawWriter;
    private string kazuya_rawTargetId;
    private float kazuya_lastVisibleElapsed;
    private Vector3 kazuya_rawStartHead;
    private Vector3 kazuya_rawLastHead;
    private Vector3 kazuya_rawTargetPoint;
    private bool recording;
    private bool confirmed;
    private int lookIndex;
    private double lookStartTime;
    private float lookStartElapsed;
    private string sessionId;
    private string participantId;
    private string conditionId;
    private string outputPath;

    public string OutputPath => outputPath;

    private void Start()
    {
        if (sessionManager == null)
            sessionManager = FindFirstObjectByType<EvacuationSessionManager>();
        if (headCamera == null)
            headCamera = Camera.main;

        if (sessionManager == null || headCamera == null)
        {
            Debug.LogError("[kazuya_Gaze] Assign SessionManager and CenterEyeAnchor Camera in the Inspector.");
            enabled = false;
            return;
        }

        sessionManager.onSessionStarted.AddListener(BeginSession);
        sessionManager.onSessionFinished.AddListener(OnSessionFinished);
        sessionManager.onSessionTimedOut.AddListener(StopSession);
        sessionManager.kazuya_OnSessionAborted += StopSession;

        // Handles StartZone.OnSceneLoad even if its Start() happened first.
        if (sessionManager.State == EvacuationState.Running)
            BeginSession();
    }

    /// <summary>Rescan after spawning new signs, or after loading a new scene.</summary>
    public void RefreshTargets()
    {
        kazuya_GazeTarget[] all = FindObjectsByType<kazuya_GazeTarget>(FindObjectsSortMode.None);
        List<kazuya_GazeTarget> found = new List<kazuya_GazeTarget>();
        foreach (kazuya_GazeTarget t in all)
            if (t != null && t.CompareTag(targetTag)) found.Add(t);
        targets = found.ToArray();
    }

    public void BeginSession()
    {
        if (recording || sessionManager == null || headCamera == null) return;
        if (sessionManager.State != EvacuationState.Running) return;

        RefreshTargets();
        participantId = sessionManager.participantId;
        conditionId = sessionManager.conditionId;
        sessionId = sessionManager.SessionStartDateTime.ToString("yyyyMMdd_HHmmss_fff")
                  + "_" + Guid.NewGuid().ToString("N").Substring(0, 6);
        lookIndex = 0;
        currentTarget = null;
        confirmed = false;

        try
        {
            string dir = Path.Combine(Application.persistentDataPath, "Logs");
            Directory.CreateDirectory(dir);
            outputPath = Path.Combine(dir, "gaze_" + SafeFileName(participantId) + "_"
                         + SafeFileName(conditionId) + "_" + sessionId + ".csv");
            writer = new StreamWriter(outputPath, false, new UTF8Encoding(false));
            writer.AutoFlush = true;
            writer.WriteLine("session_id,participant_id,condition,target_id,look_id,event_type,"
                + "event_elapsed_sec,look_start_elapsed_sec,look_duration_sec,"
                + "head_x,head_y,head_z,target_x,target_y,target_z,head_yaw_deg,distance_m,"
                + "session_key");
            recording = true;
            Debug.Log("[kazuya_Gaze] Started; targets=" + targets.Length + " file=" + outputPath);
        }
        catch (Exception ex)
        {
            Debug.LogError("[kazuya_Gaze] Could not open CSV: " + ex);
            writer?.Dispose();
            writer = null;
        }
        if (recording) kazuya_OpenRawWriter();
    }

    private void kazuya_OpenRawWriter()
    {
        try
        {
            string dir = Path.Combine(Application.persistentDataPath, "GazeRaw");
            Directory.CreateDirectory(dir);
            string path = Path.Combine(dir, "gaze_raw_" + SafeFileName(participantId)
                + "_" + SafeFileName(conditionId) + "_" + sessionId + ".csv");
            kazuya_rawWriter = new StreamWriter(path, false, new UTF8Encoding(false));
            kazuya_rawWriter.AutoFlush = true;
            kazuya_rawWriter.WriteLine("session_key,session_id,participant_id,condition,target_id,look_id,"
                + "look_start_elapsed_sec,last_visible_elapsed_sec,look_duration_sec,threshold_confirmed,"
                + "end_reason,start_head_x,start_head_y,start_head_z,last_head_x,last_head_y,last_head_z,"
                + "aim_x,aim_y,aim_z,start_distance_units,centre_angle_deg,max_distance_units,threshold_sec");
            Debug.Log("[kazuya_GazeRaw] Started: " + path);
        }
        catch (Exception ex)
        {
            Debug.LogError("[kazuya_GazeRaw] Could not open CSV: " + ex);
            kazuya_CloseRawWriter();
        }
    }

    private void kazuya_CloseRawWriter()
    {
        try { kazuya_rawWriter?.Dispose(); }
        catch (Exception ex) { Debug.LogError("[kazuya_GazeRaw] Close failed: " + ex); }
        finally { kazuya_rawWriter = null; }
    }

private void LateUpdate()
{
    if (!recording)
        return;

    double now = Time.timeAsDouble;

    kazuya_GazeTarget visible = FindBestVisibleTarget();

    if (visible != currentTarget)
    {
        EndCurrentLook();

        currentTarget = visible;

        if (currentTarget != null)
        {
            lookIndex++;
            confirmed = false;

            lookStartTime = now;
            lookStartElapsed = GetElapsed();
            kazuya_rawTargetId = currentTarget.targetId;
            kazuya_rawStartHead = headCamera.transform.position;
            kazuya_rawTargetPoint = currentTarget.GetAimPoint();

            kazuya_lastVisibleTime = now;
        }
    }

    if (currentTarget == null)
        return;

    kazuya_lastVisibleTime = now;
    kazuya_lastVisibleElapsed = GetElapsed();
    kazuya_rawLastHead = headCamera.transform.position;

    if (confirmed)
        return;

    double duration = now - lookStartTime;

    if (duration >= requiredContinuousSeconds)
    {
        confirmed = true;
        WriteEvent("confirmed", duration);
    }
}

private kazuya_GazeTarget FindBestVisibleTarget()
{
    Vector3 origin = headCamera.transform.position;
    Vector3 forward = headCamera.transform.forward;

    float minimumDot =
        Mathf.Cos(centreAngleDegrees * Mathf.Deg2Rad);

    float bestDot = minimumDot;
    kazuya_GazeTarget best = null;

    foreach (kazuya_GazeTarget target in targets)
    {
        if (target == null || !target.isActiveAndEnabled)
            continue;

        Vector3 toTarget = target.GetAimPoint() - origin;

        float distance = toTarget.magnitude;

        if (distance < 0.05f ||
            distance > maxDistanceMeters)
            continue;

        Vector3 direction = toTarget / distance;

        float dot = Vector3.Dot(forward, direction);

        if (dot < bestDot)
            continue;

        if (!kazuya_HasLineOfSight(
            origin, direction, distance, target))
            continue;

        bestDot = dot;
        best = target;
    }

    return best;
}

private bool kazuya_HasLineOfSight(
    Vector3 origin,
    Vector3 direction,
    float distance,
    kazuya_GazeTarget target)
{
    RaycastHit[] results = kazuya_visibilityHits;

    int count = Physics.RaycastNonAlloc(
        origin,
        direction,
        results,
        distance + 0.10f,
        lineOfSightMask,
        QueryTriggerInteraction.Collide
    );

    // 配列が満杯の場合は全件取得する
    if (count == results.Length)
    {
        results = Physics.RaycastAll(
            origin,
            direction,
            distance + 0.10f,
            lineOfSightMask,
            QueryTriggerInteraction.Collide
        );

        count = results.Length;
    }

    float nearestDistance = float.PositiveInfinity;
    bool nearestIsTarget = false;

    for (int i = 0; i < count; i++)
    {
        RaycastHit hit = results[i];

        if (hit.collider == null)
            continue;

        // 自分自身のVR Rigを除外する
        if (hit.collider.transform.IsChildOf(
            headCamera.transform.root))
            continue;

        bool isTarget =
            hit.collider.GetComponentInParent<
                kazuya_GazeTarget>() == target;

        // StartZone・GoalZoneなど、
        // 対象外のTriggerは無視する
        if (hit.collider.isTrigger && !isTarget)
            continue;

        if (hit.distance < nearestDistance ||
            (hit.distance == nearestDistance && !isTarget))
        {
            nearestDistance = hit.distance;
            nearestIsTarget = isTarget;
        }
    }

    return nearestIsTarget;
}

private void EndCurrentLook(string kazuya_endReason = "target_lost_or_changed")
{
    if (currentTarget == null)
        return;

    double duration = Math.Max(
        0d,
        kazuya_lastVisibleTime - lookStartTime
    );

    kazuya_WriteRawLook(duration, kazuya_endReason);
    if (confirmed)
    {
        WriteEvent("ended", duration);
    }

    currentTarget = null;
    confirmed = false;
}

    private void kazuya_WriteRawLook(double duration, string kazuya_endReason)
    {
        if (kazuya_rawWriter == null) return;
        try
        {
            string line = string.Join(",", new string[]
            {
                Csv(sessionManager.kazuya_SessionKey), Csv(sessionId),
                Csv(participantId), Csv(conditionId), Csv(kazuya_rawTargetId),
                lookIndex.ToString(CultureInfo.InvariantCulture),
                Number(lookStartElapsed), Number(kazuya_lastVisibleElapsed), Number(duration),
                confirmed ? "1" : "0", Csv(kazuya_endReason),
                Number(kazuya_rawStartHead.x), Number(kazuya_rawStartHead.y), Number(kazuya_rawStartHead.z),
                Number(kazuya_rawLastHead.x), Number(kazuya_rawLastHead.y), Number(kazuya_rawLastHead.z),
                Number(kazuya_rawTargetPoint.x), Number(kazuya_rawTargetPoint.y), Number(kazuya_rawTargetPoint.z),
                Number(Vector3.Distance(kazuya_rawStartHead, kazuya_rawTargetPoint)),
                Number(centreAngleDegrees), Number(maxDistanceMeters), Number(requiredContinuousSeconds)
            });
            kazuya_rawWriter.WriteLine(line);
            if (debugEvents) Debug.Log("[kazuya_GazeRaw] " + kazuya_rawTargetId
                + " duration=" + Number(duration) + " reason=" + kazuya_endReason);
        }
        catch (Exception ex)
        {
            Debug.LogError("[kazuya_GazeRaw] CSV write failed; raw log may be incomplete: " + ex);
            kazuya_CloseRawWriter();
        }
    }

    private void OnSessionFinished(float seconds) => StopSession();

    public void StopSession()
    {
        if (!recording) return;
        string kazuya_endReason = sessionManager.State == EvacuationState.Finished ? "goal"
            : sessionManager.State == EvacuationState.TimedOut ? "timeout"
            : sessionManager.State == EvacuationState.Aborted ? "aborted" : "session_stop";
        EndCurrentLook(kazuya_endReason);
        recording = false;
        kazuya_CloseRawWriter();
        writer?.Dispose();
        writer = null;
        if (debugEvents) Debug.Log("[kazuya_Gaze] Stopped: " + outputPath);
    }

    private void WriteEvent(string eventType, double duration)
    {
        if (writer == null || currentTarget == null) return;
        Vector3 head = headCamera.transform.position;
        Vector3 target = currentTarget.transform.position;
        string line = string.Join(",", new string[]
        {
            Csv(sessionId), Csv(participantId), Csv(conditionId), Csv(currentTarget.targetId),
            lookIndex.ToString(CultureInfo.InvariantCulture), Csv(eventType),
            Number(GetElapsed()), Number(lookStartElapsed), Number(duration),
            Number(head.x), Number(head.y), Number(head.z),
            Number(target.x), Number(target.y), Number(target.z),
            Number(headCamera.transform.eulerAngles.y),
            Number(Vector3.Distance(head, target)),
            Csv(sessionManager.kazuya_SessionKey)
        });
        try
        {
            writer.WriteLine(line);
            if (debugEvents) Debug.Log("[kazuya_Gaze] " + eventType + " "
                + currentTarget.targetId + " duration=" + Number(duration));
        }
        catch (Exception ex)
        {
            Debug.LogError("[kazuya_Gaze] CSV write failed: " + ex);
        }
    }

    private float GetElapsed() => sessionManager != null ? sessionManager.ElapsedTime : 0f;
    private static string Number(double n) => n.ToString("F3", CultureInfo.InvariantCulture);
    private static string Csv(string s) => "\"" + (s ?? "").Replace("\"", "\"\"") + "\"";
    private static string SafeFileName(string s)
    {
        if (string.IsNullOrEmpty(s)) return "unknown";
        StringBuilder b = new StringBuilder();
        foreach (char c in s)
            b.Append(char.IsLetterOrDigit(c) || c == '_' || c == '-' ? c : '_');
        return b.ToString();
    }

    private void OnApplicationPause(bool paused)
    {
        if (!paused) return;
        if (recording) EndCurrentLook("pause"); // Do not bridge a headset pause.
        writer?.Flush();
    }

    private void OnDisable()
    {
        if (sessionManager != null)
        {
            sessionManager.onSessionStarted.RemoveListener(BeginSession);
            sessionManager.onSessionFinished.RemoveListener(OnSessionFinished);
            sessionManager.onSessionTimedOut.RemoveListener(StopSession);
            sessionManager.kazuya_OnSessionAborted -= StopSession;
        }
        StopSession();
    }
}
