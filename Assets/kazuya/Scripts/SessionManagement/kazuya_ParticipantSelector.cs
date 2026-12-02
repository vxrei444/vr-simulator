
using System.Globalization;
using TMPro;
using UnityEngine;
using XR = UnityEngine.XR;

/// <summary>
/// 担当: kazuya
/// StartSceneで参加者IDを管理する。
/// Xボタンで減少、Yボタンで増加。
/// PlayerPrefsを使用してScene遷移・再起動後も保持する。
/// </summary>
[DisallowMultipleComponent]
public sealed class kazuya_ParticipantSelector : MonoBehaviour
{
    private const string kazuya_PrefsKey =
        "kazuya.participant.number.v1";

    private const int kazuya_MinNumber = 0;
    private const int kazuya_MaxNumber = 9999;

    [Header("Participant ID display")]
    [SerializeField]
    private TMP_Text kazuya_participantText;

    [Header("Input settings")]
    [SerializeField]
    private bool kazuya_enableControllerInput = true;

    [SerializeField]
    private bool kazuya_enableKeyboardInput = true;

    private int kazuya_currentNumber;

    private bool kazuya_previousX;
    private bool kazuya_previousY;
    private bool kazuya_inputReady;

    // kazuya: session mode is intentionally not persisted in PlayerPrefs.
    // Reset on a new application/Play Mode launch, not on scene transitions.
    private static bool kazuya_isProduction;
    private bool kazuya_modeArmed;
    private double kazuya_modeHoldStart = -1d;
    private const double kazuya_ModeHoldSeconds = 2d;

    [RuntimeInitializeOnLoadMethod(RuntimeInitializeLoadType.SubsystemRegistration)]
    private static void kazuya_ResetModeAtLaunch()
    {
        kazuya_isProduction = false;
    }

    public static string kazuya_GetSessionType()
    {
        return kazuya_isProduction && PlayerPrefs.GetInt(kazuya_PrefsKey, 0) > 0
            ? "production" : "development";
    }

    private void kazuya_ToggleMode()
    {
        if (kazuya_currentNumber == 0)
        {
            kazuya_isProduction = false;
            Debug.LogWarning("[kazuya_SessionMode] P00 is reserved for development.");
        }
        else
        {
            kazuya_isProduction = !kazuya_isProduction;
        }
        kazuya_UpdateDisplay();
        Debug.Log("[kazuya_SessionMode] Selected: " + kazuya_GetSessionType());
    }

    private void kazuya_ResetModeInput()
    {
        kazuya_modeArmed = false;
        kazuya_modeHoldStart = -1d;
    }

    private void kazuya_ReadModeController()
    {
        XR.InputDevice device = XR.InputDevices.GetDeviceAtXRNode(XR.XRNode.RightHand);
        if (!device.isValid ||
            !device.TryGetFeatureValue(XR.CommonUsages.primaryButton, out bool aPressed) ||
            !device.TryGetFeatureValue(XR.CommonUsages.secondaryButton, out bool bPressed))
        {
            kazuya_ResetModeInput();
            return;
        }

        // Require both buttons released before arming, including after reconnect.
        if (!aPressed && !bPressed)
        {
            kazuya_modeArmed = true;
            kazuya_modeHoldStart = -1d;
            return;
        }
        if (!kazuya_modeArmed) return;
        if (!aPressed || !bPressed)
        {
            kazuya_modeHoldStart = -1d;
            return;
        }
        double now = Time.unscaledTimeAsDouble;
        if (kazuya_modeHoldStart < 0d)
            kazuya_modeHoldStart = now;
        if (now - kazuya_modeHoldStart < kazuya_ModeHoldSeconds) return;

        // One toggle per hold; release BOTH buttons to rearm.
        kazuya_ResetModeInput();
        kazuya_ToggleMode();
    }

    private void Awake()
    {
        kazuya_currentNumber = Mathf.Clamp(
            PlayerPrefs.GetInt(kazuya_PrefsKey, 0),
            kazuya_MinNumber,
            kazuya_MaxNumber
        );

        kazuya_UpdateDisplay();

        Debug.Log(
            "[kazuya_Participant] Loaded: "
            + kazuya_GetParticipantId()
        );
    }

    private void Update()
    {
        if (kazuya_enableControllerInput)
        {
            kazuya_ReadController();
            kazuya_ReadModeController();
        }
        else
        {
            kazuya_ResetModeInput();
        }

        if (kazuya_enableKeyboardInput)
            kazuya_ReadKeyboard();
    }

    public static string kazuya_GetParticipantId()
    {
        int number = Mathf.Clamp(
            PlayerPrefs.GetInt(kazuya_PrefsKey, 0),
            kazuya_MinNumber,
            kazuya_MaxNumber
        );

        return "P" + number.ToString(
            "D2",
            CultureInfo.InvariantCulture
        );
    }

    public void kazuya_NextParticipant()
    {
        kazuya_SetNumber(kazuya_currentNumber + 1);
    }

    public void kazuya_PreviousParticipant()
    {
        kazuya_SetNumber(kazuya_currentNumber - 1);
    }

    private void kazuya_SetNumber(int number)
    {
        number = Mathf.Clamp(
            number,
            kazuya_MinNumber,
            kazuya_MaxNumber
        );

        if (number == kazuya_currentNumber)
            return;

        kazuya_currentNumber = number;
        if (number == 0)
            kazuya_isProduction = false;

        PlayerPrefs.SetInt(
            kazuya_PrefsKey,
            kazuya_currentNumber
        );

        PlayerPrefs.Save();

        kazuya_UpdateDisplay();

        Debug.Log(
            "[kazuya_Participant] Changed: "
            + kazuya_GetParticipantId()
        );
    }

    private void kazuya_UpdateDisplay()
    {
        if (kazuya_participantText == null)
            return;

        string id = "P" + kazuya_currentNumber.ToString(
            "D2",
            CultureInfo.InvariantCulture
        );

        kazuya_participantText.text =
            "Participant ID: " + id
            + "\nMode: " + kazuya_GetSessionType().ToUpperInvariant()
            + "\nX: Previous / Y: Next"
            + "\nHold A+B (2s): Mode";
    }

    private void kazuya_ReadController()
    {
        XR.InputDevice device =
            XR.InputDevices.GetDeviceAtXRNode(
                XR.XRNode.LeftHand
            );

        if (!device.isValid ||
            !device.TryGetFeatureValue(
                XR.CommonUsages.primaryButton,
                out bool xPressed
            ) ||
            !device.TryGetFeatureValue(
                XR.CommonUsages.secondaryButton,
                out bool yPressed
            ))
        {
            kazuya_inputReady = false;
            return;
        }

        // 接続直後やScene遷移直後の誤入力を防ぐ
        if (!kazuya_inputReady)
        {
            kazuya_previousX = xPressed;
            kazuya_previousY = yPressed;
            kazuya_inputReady = true;
            return;
        }

        bool xDown = xPressed && !kazuya_previousX;
        bool yDown = yPressed && !kazuya_previousY;

        kazuya_previousX = xPressed;
        kazuya_previousY = yPressed;

        // 同時押しは無視する
        if (xPressed && yPressed)
            return;

        if (xDown)
            kazuya_PreviousParticipant();
        else if (yDown)
            kazuya_NextParticipant();
    }

    private void kazuya_ReadKeyboard()
    {
        // PC上での動作確認用
        if (!Application.isEditor)
            return;

#if ENABLE_INPUT_SYSTEM
        var keyboard =
            UnityEngine.InputSystem.Keyboard.current;

        if (keyboard == null)
            return;

        if (keyboard.f7Key.wasPressedThisFrame)
            kazuya_PreviousParticipant();

        if (keyboard.f8Key.wasPressedThisFrame)
            kazuya_NextParticipant();

#elif ENABLE_LEGACY_INPUT_MANAGER
        if (Input.GetKeyDown(KeyCode.F7))
            kazuya_PreviousParticipant();

        if (Input.GetKeyDown(KeyCode.F8))
            kazuya_NextParticipant();
#endif
    }

    private void OnApplicationFocus(bool hasFocus)
    {
        kazuya_ResetModeInput();
    }

    private void OnApplicationPause(bool paused)
    {
        kazuya_inputReady = false;
        kazuya_ResetModeInput();

        if (paused)
            PlayerPrefs.Save();
    }
}
