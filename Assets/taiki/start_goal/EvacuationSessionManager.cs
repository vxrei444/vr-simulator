using System;
using System.IO;
using UnityEngine;
using UnityEngine.Events;
using UnityEngine.SceneManagement;

/// <summary>
/// 避難セッション全体の状態（待機→計測中→ゴール/時間切れ）を管理する。
/// シーンに1つだけ置く。StartZone / GoalZone から呼ばれる。
/// </summary>
public enum EvacuationState { Waiting, Running, Finished, TimedOut, Aborted }

public class EvacuationSessionManager : MonoBehaviour
{
    public static EvacuationSessionManager Instance { get; private set; }

    [Header("実験条件（ログに記録される）")]
    public string participantId = "P00";
    [Tooltip("A: 目印なし / B: 床矢印 / C: 光る看板 / D: 動的矢印")]
    public string conditionId = "A";

    [Header("制限時間（秒）。0以下で無制限")]
    public float timeLimit = 300f;

    [Header("結果CSVのファイル名（persistentDataPath に保存）")]
    public string resultFileName = "evacuation_results.csv";

    [Header("イベント（ログ記録・UI表示などをここに繋ぐ）")]
    public UnityEvent onSessionStarted;
    public UnityEvent<float> onSessionFinished;   // 引数: 脱出時間(秒)
    public UnityEvent onSessionTimedOut;

    public EvacuationState State { get; private set; } = EvacuationState.Waiting;
    public DateTime SessionStartDateTime { get; private set; }
    // kazuya: 同一試行のCSVを対応付ける共通キー
    public string kazuya_SessionKey { get; private set; }
        = "";
    // kazuya: ファイル名に使用できない文字を置換する
    private static string kazuya_SafeFileName(string value)
    {
        if (string.IsNullOrEmpty(value))
            return "NA";

        return string.Join(
            "_",
            value.Split(Path.GetInvalidFileNameChars())
        );
    }
    public string ReachedGoalName { get; private set; } = "";
    // kazuya: capture staff-selected mode once at session start; default to development.
    public string kazuya_SessionType { get; private set; } = "development";

    /// <summary>計測中は現在の経過時間、終了後は確定タイムを返す</summary>
    public float ElapsedTime => State == EvacuationState.Running ? Time.time - startTime : finalTime;

    float startTime;
    float finalTime;

    // kazuya: explicit staff-directed cancellation, not a headset-pause detector.
    private bool kazuya_abortArmed;
    private double kazuya_abortHoldStart = -1d;
    private const double kazuya_AbortHoldSeconds = 2d;
    public event Action kazuya_OnSessionAborted;

    private bool kazuya_IsVREvacuationScene()
    {
        string name = gameObject.scene.name;
        return name == "VR_kazuya_1129_実験場A" ||
               name == "VR_kazuya_1129_実験場B" ||
               name == "VR_kazuya_1129_実験場C";
    }

    private void kazuya_ResetAbortInput()
    {
        kazuya_abortArmed = false;
        kazuya_abortHoldStart = -1d;
    }

    private void kazuya_ReadAbortInput()
    {
        if (State != EvacuationState.Running || !kazuya_IsVREvacuationScene())
        {
            kazuya_ResetAbortInput();
            return;
        }

        var device = UnityEngine.XR.InputDevices.GetDeviceAtXRNode(UnityEngine.XR.XRNode.LeftHand);
        if (!device.isValid ||
            !device.TryGetFeatureValue(UnityEngine.XR.CommonUsages.primaryButton, out bool xPressed) ||
            !device.TryGetFeatureValue(UnityEngine.XR.CommonUsages.secondaryButton, out bool yPressed))
        {
            kazuya_ResetAbortInput();
            return;
        }
        // Require a release after the session starts or the device reconnects.
        if (!xPressed && !yPressed)
        {
            kazuya_abortArmed = true;
            kazuya_abortHoldStart = -1d;
            return;
        }
        if (!kazuya_abortArmed) return;
        if (!xPressed || !yPressed)
        {
            kazuya_abortHoldStart = -1d;
            return;
        }
        double now = Time.unscaledTimeAsDouble;
        if (kazuya_abortHoldStart < 0d) kazuya_abortHoldStart = now;
        if (now - kazuya_abortHoldStart < kazuya_AbortHoldSeconds) return;
        kazuya_ResetAbortInput();
        kazuya_AbortSession();
    }

    private void OnApplicationPause(bool paused)
    {
        kazuya_ResetAbortInput();
    }

    private void OnApplicationFocus(bool hasFocus)
    {
        kazuya_ResetAbortInput();
    }

    // Only explicit cancellation while running; never classify a normal pause as GiveUp.
    public void kazuya_AbortSession()
    {
        if (State != EvacuationState.Running || !kazuya_IsVREvacuationScene()) return;
        EndSession(EvacuationState.Aborted, "");
    }

    private void kazuya_NotifyAborted()
    {
        // One failing logger must not prevent other loggers from closing.
        var handlers = kazuya_OnSessionAborted;
        if (handlers != null)
        {
            foreach (Action handler in handlers.GetInvocationList())
            {
                try { handler(); }
                catch (Exception ex) { Debug.LogError("[kazuya_Abort] Logger failed: " + ex); }
            }
        }
        Debug.Log("[kazuya_Abort] Session ended: " + kazuya_SessionKey);
        // The existing ResultScene has only Goal/Timeout handling; do not mislabel abort.
        const string startScene = "VR_kazuya_1129_StartScene";
        if (Application.CanStreamedLevelBeLoaded(startScene))
            SceneManager.LoadScene(startScene);
        else
            Debug.LogError("[kazuya_Abort] StartScene missing from build; logs have been finalized.");
    }

    void Awake()
    {
        if (Instance != null && Instance != this)
        {
            Debug.LogWarning("[Session] EvacuationSessionManager がシーンに複数あります。");
            Destroy(gameObject);
            return;
        }
        Instance = this;
    }

    void Update()
    {
        if (State == EvacuationState.Running && timeLimit > 0f && Time.time - startTime >= timeLimit)
        {
            EndSession(EvacuationState.TimedOut, "");
        }

        kazuya_ReadAbortInput();

#if ENABLE_LEGACY_INPUT_MANAGER
        // エディタでのデバッグ用（ヘッドセットなしで確認するとき）
        if (Input.GetKeyDown(KeyCode.S)) StartSession();
        if (Input.GetKeyDown(KeyCode.G)) ReachGoal("DebugKey");
        if (Input.GetKeyDown(KeyCode.R)) RestartScene();
#endif
    }
    // 担当: kazuya
// StartSceneで選択した参加者IDを実験開始前に反映する。
private void kazuya_ApplyParticipantId()
{
    string sceneName = gameObject.scene.name;

    // 今回使用する実験場A・B・Cだけを対象とする。
    if (sceneName != "VR_kazuya_1129_実験場A" &&
        sceneName != "VR_kazuya_1129_実験場B" &&
        sceneName != "VR_kazuya_1129_実験場C")
    {
        return;
    }

    int number = Mathf.Clamp(
        PlayerPrefs.GetInt(
            "kazuya.participant.number.v1", 0
        ),
        0,
        9999
    );

    participantId = "P" + number.ToString(
        "D2",
        System.Globalization.CultureInfo.InvariantCulture
    );
    kazuya_SessionType = number == 0 ? "development"
        : kazuya_ParticipantSelector.kazuya_GetSessionType();
}

    // kazuya: one metadata CSV per trial; existing log formats remain unchanged.
    private void kazuya_WriteSessionMetadata()
    {
        string sceneName = gameObject.scene.name;
        if (sceneName != "VR_kazuya_1129_実験場A" &&
            sceneName != "VR_kazuya_1129_実験場B" &&
            sceneName != "VR_kazuya_1129_実験場C") return;

        try
        {
            string dir = Path.Combine(Application.persistentDataPath, "SessionMetadata");
            Directory.CreateDirectory(dir);
            string path = Path.Combine(dir, "session_" + kazuya_SessionKey + ".csv");
            var ic = System.Globalization.CultureInfo.InvariantCulture;
            string line = string.Join(",", new string[]
            {
                kazuya_MetadataCsv(kazuya_SessionKey),
                kazuya_MetadataCsv(participantId),
                kazuya_MetadataCsv(conditionId),
                kazuya_MetadataCsv(kazuya_SessionType),
                kazuya_MetadataCsv(SessionStartDateTime.ToString("o", ic)),
                kazuya_MetadataCsv(sceneName),
                kazuya_MetadataCsv(Application.buildGUID),
                kazuya_MetadataCsv(Application.version),
                kazuya_MetadataCsv(Application.unityVersion),
                kazuya_MetadataCsv(Application.identifier),
                kazuya_MetadataCsv(Application.platform.ToString()),
                Application.isEditor ? "1" : "0",
                timeLimit.ToString("R", ic),
                "1"
            });
            // Do not overwrite an earlier trial's metadata if a key collides.
            using (var stream = new FileStream(path, FileMode.CreateNew, FileAccess.Write, FileShare.Read))
            using (var w = new StreamWriter(stream, new System.Text.UTF8Encoding(false)))
            {
                w.WriteLine("session_key,participant_id,condition,session_type,start_datetime_iso,scene_name,build_id,app_version,unity_version,app_identifier,platform,is_editor,time_limit_sec,schema_version");
                w.WriteLine(line);
            }
            Debug.Log("[kazuya_SessionMetadata] Saved: " + path);
        }
        catch (Exception ex)
        {
            // Do not interrupt the existing evacuation/logging flow on metadata failure.
            Debug.LogError("[kazuya_SessionMetadata] Write failed: " + ex);
        }
    }

    private static string kazuya_MetadataCsv(string value)
    {
        return "\"" + (value ?? "").Replace("\"", "\"\"") + "\"";
    }

    /// <summary>計測開始。待機中のときだけ有効（多重スタート防止）</summary>
public void StartSession()
{
    if (State != EvacuationState.Waiting) return;

    // kazuya: 参加者IDの確定
    kazuya_ApplyParticipantId();

    startTime = Time.time;
    SessionStartDateTime = DateTime.Now;

    // kazuya: 共通Session Keyの生成
    kazuya_SessionKey =
        SessionStartDateTime.ToString("yyyyMMdd_HHmmss")
        + "_" + kazuya_SafeFileName(participantId)
        + "_" + kazuya_SafeFileName(conditionId);

    State = EvacuationState.Running;

    // kazuya: save metadata before other loggers receive the start event.
    kazuya_WriteSessionMetadata();

    Debug.Log(
        $"[Session] START  participant={participantId} "
        + $"condition={conditionId}"
    );

    Debug.Log(
        $"[kazuya_Session] Key={kazuya_SessionKey}"
    );

    onSessionStarted?.Invoke();
}

    /// <summary>ゴール到達。計測中のときだけ有効（多重ゴール防止）</summary>
    public void ReachGoal(string goalName)
    {
        if (State != EvacuationState.Running) return;
        EndSession(EvacuationState.Finished, goalName);
    }

    public void RestartScene()
    {
        SceneManager.LoadScene(SceneManager.GetActiveScene().buildIndex);
    }

    void EndSession(EvacuationState endState, string goalName)
    {
        finalTime = Time.time - startTime;
        State = endState;
        ReachedGoalName = goalName;

        // Aborted is v2-only so old analyses cannot count it as goal/timeout.
        if (endState == EvacuationState.Aborted)
        {
            kazuya_WriteResultV2();
            kazuya_NotifyAborted();
            return;
        }
        WriteResult();
        kazuya_WriteResultV2();

        if (endState == EvacuationState.Finished)
        {
            Debug.Log($"[Session] GOAL  exit={goalName} time={finalTime:F2}s");
            onSessionFinished?.Invoke(finalTime);
        }
        else
        {
            Debug.Log($"[Session] TIME OUT  ({timeLimit}s)");
            onSessionTimedOut?.Invoke();
        }
    }

    // kazuya: keep the legacy six-column CSV intact; write version 2 separately.
    private void kazuya_WriteResultV2()
    {
        string sceneName = gameObject.scene.name;
        if (sceneName != "VR_kazuya_1129_実験場A" &&
            sceneName != "VR_kazuya_1129_実験場B" &&
            sceneName != "VR_kazuya_1129_実験場C") return;
        if (State != EvacuationState.Finished && State != EvacuationState.TimedOut &&
            State != EvacuationState.Aborted) return;

        const string header = "start_datetime,participant_id,condition,result,escape_time_sec,goal_name,session_key,session_type,build_id,scene_name,schema_version";
        try
        {
            string path = Path.Combine(Application.persistentDataPath, "evacuation_results_v2.csv");
            string legacyPath = Path.Combine(Application.persistentDataPath, resultFileName);
            if (string.Equals(Path.GetFullPath(path), Path.GetFullPath(legacyPath), StringComparison.OrdinalIgnoreCase))
                throw new InvalidOperationException("Legacy and v2 result paths must be different.");
            if (string.IsNullOrEmpty(kazuya_SessionKey))
                throw new InvalidOperationException("Missing session key.");

            var ic = System.Globalization.CultureInfo.InvariantCulture;
            string result = State == EvacuationState.Finished ? "goal"
                : State == EvacuationState.Aborted ? "aborted" : "timeout";
            string line = string.Join(",", new string[]
            {
                kazuya_MetadataCsv(SessionStartDateTime.ToString("yyyy-MM-dd HH:mm:ss", ic)),
                kazuya_MetadataCsv(participantId),
                kazuya_MetadataCsv(conditionId),
                kazuya_MetadataCsv(result),
                finalTime.ToString("F3", ic),
                kazuya_MetadataCsv(ReachedGoalName),
                kazuya_MetadataCsv(kazuya_SessionKey),
                kazuya_MetadataCsv(kazuya_SessionType),
                kazuya_MetadataCsv(Application.buildGUID),
                kazuya_MetadataCsv(sceneName),
                "2"
            });

            using (var stream = new FileStream(path, FileMode.OpenOrCreate, FileAccess.ReadWrite, FileShare.Read))
            {
                bool isNew = stream.Length == 0;
                if (!isNew)
                {
                    using (var reader = new StreamReader(stream, System.Text.Encoding.UTF8, true, 1024, true))
                    {
                        if (reader.ReadLine() != header)
                            throw new InvalidDataException("Unexpected v2 result CSV header.");
                    }
                    stream.Seek(-1, SeekOrigin.End);
                    if (stream.ReadByte() != 10)
                        throw new InvalidDataException("Incomplete v2 result CSV last line.");
                }
                stream.Seek(0, SeekOrigin.End);
                using (var w = new StreamWriter(stream, new System.Text.UTF8Encoding(false), 1024, true))
                {
                    if (isNew) w.WriteLine(header);
                    w.WriteLine(line);
                }
            }
            Debug.Log("[kazuya_ResultV2] Saved: " + path);
        }
        catch (Exception ex)
        {
            // Preserve the existing result/UI event flow if the additional log fails.
            Debug.LogError("[kazuya_ResultV2] Write failed: " + ex);
        }
    }

    /// <summary>1プレイ1行で結果をCSVに追記する（Python分析用）</summary>
    void WriteResult()
    {
        try
        {
            string path = Path.Combine(Application.persistentDataPath, resultFileName);
            bool isNew = !File.Exists(path);
            using (var w = new StreamWriter(path, append: true))
            {
                if (isNew)
                    w.WriteLine("start_datetime,participant_id,condition,result,escape_time_sec,goal_name");

                string result = State == EvacuationState.Finished ? "goal" : "timeout";
                w.WriteLine($"{SessionStartDateTime:yyyy-MM-dd HH:mm:ss},{participantId},{conditionId},{result},{finalTime:F3},{ReachedGoalName}");
            }
            Debug.Log($"[Session] 結果を保存: {path}");
        }
        catch (Exception e)
        {
            Debug.LogError($"[Session] 結果CSVの書き込みに失敗: {e.Message}");
        }
    }
}
