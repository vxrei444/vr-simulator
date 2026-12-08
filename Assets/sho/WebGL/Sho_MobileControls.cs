using UnityEngine;
using UnityEngine.InputSystem;
using UnityEngine.SceneManagement;
using UnityEngine.UI;

/// <summary>
/// スマホ（WebGL をスマホのブラウザで開いたとき）用の簡易コントローラー。
/// シーンに置く必要はなく、起動時に自動で作られる（シーン切り替え後も残る）。
///   ・左下のスティック … 移動（Sho_PlayerMovements と同じ速さ）
///   ・画面の右半分をドラッグ … 見回す
///   ・RUN ボタン … 押している間 走る / CROUCH ボタン … しゃがむ・立つ の切り替え
/// スマホのときは Sho_PlayerMovements を止めて、こちらが CharacterController を動かす。
/// PC のブラウザではコントローラーは出さず、Player の切り替えだけ行う（キーボード＋マウスで操作）。
/// エディタで試すときは Tools > WebGL > Test Touch Controls In Editor をオンにすると、マウスをタッチの代わりに使える。
/// ※WebGL 版のローカル用。GitHub には上げない。
/// </summary>
public class Sho_MobileControls : MonoBehaviour
{
    [Header("操作感")]
    public float lookSensitivity = 0.12f;     // 1 ピクセルあたりの回転 [度]（画面の大きさで補正）
    public float stickRadius = 110f;          // スティックの半径 [基準解像度のピクセル]
    public float deadZone = 0.12f;

    static Sho_MobileControls instance;

    Sho_PlayerMovements pm;
    CharacterController cc;
    Transform player;
    float pitch, yaw, vy;
    bool crouching;

    // タッチ
    int stickId = -1, lookId = -1;
    Vector2 stickStart, stickVec, lookLast;
    bool runHeld;

    // UI
    Canvas canvas;
    RectTransform stickBase, stickKnob, runBtn, crouchBtn;
    Image runImg, crouchImg;
    Text crouchLabel;

    bool touchMode;   // true: タッチ操作（スマホ） / false: PC のブラウザ（キーボード＋マウスのまま）

    [RuntimeInitializeOnLoadMethod(RuntimeInitializeLoadType.AfterSceneLoad)]
    static void Boot()
    {
        bool mobile = Application.isMobilePlatform;
        bool web = Application.platform == RuntimePlatform.WebGLPlayer;
#if UNITY_EDITOR
        mobile |= UnityEditor.EditorPrefs.GetBool("Sho_MobileTouchTest", false);
#endif
        if (!(web || mobile) || instance != null) return;
        var go = new GameObject("Sho_MobileControls");
        DontDestroyOnLoad(go);
        instance = go.AddComponent<Sho_MobileControls>();
        instance.touchMode = mobile;
    }

    void Start()
    {
        Application.targetFrameRate = 60;
        Screen.sleepTimeout = SleepTimeout.NeverSleep;
        BuildUI();
        SceneManager.sceneLoaded += (_, __) => FindPlayer();
        FindPlayer();
    }

    // 最終版のシーンは Quest 用の OVRCameraRig で動いていて、PC 用の Player（Sho_PlayerMovements）は非表示になっている。
    // ブラウザでは Quest のカメラは動かないので、OVRCameraRig を止めて PC 用の Player に切り替える。
    void SwapToDesktopPlayer()
    {
        var all = FindObjectsByType<Sho_PlayerMovements>(FindObjectsInactive.Include, FindObjectsSortMode.None);
        if (all.Length == 0) return;
        var p = all[0];
        if (p.gameObject.activeInHierarchy) return;
        foreach (var mb in FindObjectsByType<MonoBehaviour>(FindObjectsInactive.Exclude, FindObjectsSortMode.None))
        {
            if (mb == null) continue;
            var n = mb.GetType().Name;
            if (n == "OVRCameraRig" || n == "OVRManager")
            {
                var root = mb.transform.root;
                if (root.GetComponentInChildren<Sho_PlayerMovements>(true) != null) root = mb.transform; // Player と同じ親なら自分だけ止める
                if (root.gameObject.activeSelf) { root.gameObject.SetActive(false); Debug.Log("[Sho_MobileControls] Quest 用カメラを停止: " + root.name); }
            }
        }
        // Player の親も含めて表示する
        for (var t = p.transform; t != null; t = t.parent) if (!t.gameObject.activeSelf) t.gameObject.SetActive(true);
        Debug.Log("[Sho_MobileControls] PC 用 Player に切り替え");
    }

    void FindPlayer()
    {
        SwapToDesktopPlayer();
        pm = FindFirstObjectByType<Sho_PlayerMovements>();
        cc = null; player = null;
        if (pm == null || !touchMode) { SetUIVisible(false); pm = null; return; }
        pm.enabled = false;                       // キーボード操作は止める
        player = pm.transform;
        cc = pm.GetComponent<CharacterController>();
        Vector3 e = player.localEulerAngles;
        yaw = e.y;
        pitch = e.x > 180f ? e.x - 360f : e.x;
        vy = 0f; crouching = false;
        Cursor.lockState = CursorLockMode.None;
        Cursor.visible = true;
        SetUIVisible(cc != null);
        Debug.Log("[Sho_MobileControls] タッチ操作 ON: " + player.name);
    }

    void SetUIVisible(bool v) { if (canvas != null) canvas.enabled = v; }

    void Update()
    {
        if (pm == null || cc == null || !cc.enabled) return;
        ReadTouches();
        Move();
    }

    // ---------------- 入力 ----------------
    float Scale => canvas != null ? canvas.scaleFactor : 1f;

    void ReadTouches()
    {
        runHeld = false;
        bool crouchTap = false;

        var ts = Touchscreen.current;
        if (ts != null)
        {
            foreach (var t in ts.touches)
            {
                var ph = t.phase.ReadValue();
                if (ph == UnityEngine.InputSystem.TouchPhase.None) continue;
                HandlePointer(t.touchId.ReadValue(), t.position.ReadValue(), ph, ref crouchTap);
            }
        }
#if UNITY_EDITOR
        // エディタではマウスを 1 本の指として扱う
        else if (Mouse.current != null)
        {
            var m = Mouse.current;
            var ph = m.leftButton.wasPressedThisFrame ? UnityEngine.InputSystem.TouchPhase.Began
                   : m.leftButton.wasReleasedThisFrame ? UnityEngine.InputSystem.TouchPhase.Ended
                   : m.leftButton.isPressed ? UnityEngine.InputSystem.TouchPhase.Moved
                   : UnityEngine.InputSystem.TouchPhase.None;
            if (ph != UnityEngine.InputSystem.TouchPhase.None) HandlePointer(1, m.position.ReadValue(), ph, ref crouchTap);
        }
#endif
        // ゲームパッド（つながっていれば）
        var gp = Gamepad.current;
        if (gp != null)
        {
            Vector2 ls = gp.leftStick.ReadValue();
            if (stickId < 0 && ls.sqrMagnitude > deadZone * deadZone) stickVec = ls;
            Vector2 rs = gp.rightStick.ReadValue();
            yaw += rs.x * 120f * Time.deltaTime;
            pitch -= rs.y * 90f * Time.deltaTime;
            runHeld |= gp.leftTrigger.isPressed || gp.leftStickButton.isPressed;
            crouchTap |= gp.buttonEast.wasPressedThisFrame;
        }

        if (crouchTap) crouching = !crouching;

        // 見た目
        stickKnob.anchoredPosition = stickVec * stickRadius;
        runImg.color = runHeld ? new Color(1f, 0.55f, 0.2f, 0.75f) : new Color(1f, 1f, 1f, 0.28f);
        crouchImg.color = crouching ? new Color(0.3f, 0.7f, 1f, 0.75f) : new Color(1f, 1f, 1f, 0.28f);
        crouchLabel.text = crouching ? "STAND" : "CROUCH";
    }

    void HandlePointer(int id, Vector2 pos, UnityEngine.InputSystem.TouchPhase ph, ref bool crouchTap)
    {
        bool began = ph == UnityEngine.InputSystem.TouchPhase.Began;
        bool ended = ph == UnityEngine.InputSystem.TouchPhase.Ended || ph == UnityEngine.InputSystem.TouchPhase.Canceled;

        // ボタン
        if (Hit(runBtn, pos) && id != stickId && id != lookId) { if (!ended) runHeld = true; return; }
        if (began && Hit(crouchBtn, pos)) { crouchTap = true; return; }
        if (Hit(crouchBtn, pos) && id != stickId && id != lookId) return;

        if (began)
        {
            if (pos.x < Screen.width * 0.5f && stickId < 0)
            {
                stickId = id; stickStart = pos;
                stickBase.position = pos;          // 触った場所にスティックを出す
            }
            else if (pos.x >= Screen.width * 0.5f && lookId < 0)
            {
                lookId = id; lookLast = pos;
            }
            return;
        }

        if (id == stickId)
        {
            if (ended) { stickId = -1; stickVec = Vector2.zero; ResetStick(); return; }
            Vector2 d = (pos - stickStart) / (stickRadius * Scale);
            stickVec = Vector2.ClampMagnitude(d, 1f);
            if (stickVec.magnitude < deadZone) stickVec = Vector2.zero;
        }
        else if (id == lookId)
        {
            if (ended) { lookId = -1; return; }
            Vector2 d = pos - lookLast;
            lookLast = pos;
            float k = lookSensitivity * 1080f / Mathf.Max(Screen.height, 1);
            yaw += d.x * k * 1.6f;
            pitch -= d.y * k * 1.6f;
        }
    }

    static bool Hit(RectTransform r, Vector2 screenPos) =>
        r != null && RectTransformUtility.RectangleContainsScreenPoint(r, screenPos, null);

    // ---------------- 移動（Sho_PlayerMovements と同じ計算） ----------------
    void Move()
    {
        pitch = Mathf.Clamp(pitch, -80f, 80f);
        player.localEulerAngles = new Vector3(pitch, yaw, 0f);

        bool run = runHeld && !crouching;
        pm.isCrouching = crouching;
        pm.isFastMoving = run && stickVec.sqrMagnitude > 0.01f;
        float speed = crouching ? pm.crouchSpeed : run ? pm.fastSpeed : pm.walkSpeed;

        Vector3 f = player.forward; f.y = 0f; f.Normalize();
        Vector3 r = player.right; r.y = 0f; r.Normalize();
        Vector3 move = (f * stickVec.y + r * stickVec.x) * speed;

        if (cc.isGrounded && vy < 0f) vy = -0.5f;
        vy += pm.gravity * Time.deltaTime;
        move.y = vy;
        cc.Move(move * Time.deltaTime);

        float target = crouching ? pm.crouchingHeight : pm.standingHeight;
        cc.height = Mathf.Lerp(cc.height, target, pm.postureChangeSpeed * Time.deltaTime * 10f);
    }

    // ---------------- UI（見た目だけ。判定は上で自前で行う） ----------------
    void ResetStick()
    {
        stickBase.anchoredPosition = new Vector2(220f, 220f);
        stickKnob.anchoredPosition = Vector2.zero;
    }

    void BuildUI()
    {
        var cgo = new GameObject("MobileCanvas", typeof(Canvas), typeof(CanvasScaler));
        cgo.transform.SetParent(transform, false);
        canvas = cgo.GetComponent<Canvas>();
        canvas.renderMode = RenderMode.ScreenSpaceOverlay;
        canvas.sortingOrder = 1000;
        var cs = cgo.GetComponent<CanvasScaler>();
        cs.uiScaleMode = CanvasScaler.ScaleMode.ScaleWithScreenSize;
        cs.referenceResolution = new Vector2(1920, 1080);
        cs.matchWidthOrHeight = 1f;

        Sprite circle = MakeCircle(128);

        stickBase = MakeImage("StickBase", canvas.transform, circle, new Vector2(stickRadius * 2f, stickRadius * 2f), new Color(1, 1, 1, 0.18f), out _);
        stickBase.anchorMin = stickBase.anchorMax = Vector2.zero;
        stickKnob = MakeImage("StickKnob", stickBase, circle, new Vector2(stickRadius, stickRadius), new Color(1, 1, 1, 0.5f), out _);
        ResetStick();

        runBtn = MakeButton("RUN", circle, new Vector2(-200f, 300f), 170f, out runImg, out _);
        crouchBtn = MakeButton("CROUCH", circle, new Vector2(-360f, 140f), 170f, out crouchImg, out crouchLabel);

        var hint = new GameObject("Hint", typeof(RectTransform)).AddComponent<Text>();
        hint.transform.SetParent(canvas.transform, false);
        hint.font = Resources.GetBuiltinResource<Font>("LegacyRuntime.ttf");
        hint.fontSize = 30; hint.color = new Color(1, 1, 1, 0.6f);
        hint.alignment = TextAnchor.UpperCenter;
        hint.text = "左: 移動　右: ドラッグで見回す";
        hint.raycastTarget = false;
        var hr = hint.rectTransform;
        hr.anchorMin = new Vector2(0, 1); hr.anchorMax = new Vector2(1, 1);
        hr.pivot = new Vector2(0.5f, 1); hr.sizeDelta = new Vector2(0, 60); hr.anchoredPosition = new Vector2(0, -16);
        Destroy(hint.gameObject, 8f);
    }

    RectTransform MakeButton(string label, Sprite s, Vector2 posFromBottomRight, float size, out Image img, out Text txt)
    {
        var rt = MakeImage(label + "Btn", canvas.transform, s, new Vector2(size, size), new Color(1, 1, 1, 0.28f), out img);
        rt.anchorMin = rt.anchorMax = new Vector2(1, 0);
        rt.anchoredPosition = posFromBottomRight;
        txt = new GameObject("Label", typeof(RectTransform)).AddComponent<Text>();
        txt.transform.SetParent(rt, false);
        txt.font = Resources.GetBuiltinResource<Font>("LegacyRuntime.ttf");
        txt.fontSize = 30; txt.fontStyle = FontStyle.Bold;
        txt.alignment = TextAnchor.MiddleCenter; txt.color = Color.white; txt.text = label;
        txt.raycastTarget = false;
        var tr = txt.rectTransform; tr.anchorMin = Vector2.zero; tr.anchorMax = Vector2.one; tr.sizeDelta = Vector2.zero;
        return rt;
    }

    static RectTransform MakeImage(string name, Transform parent, Sprite s, Vector2 size, Color c, out Image img)
    {
        var go = new GameObject(name, typeof(RectTransform), typeof(Image));
        go.transform.SetParent(parent, false);
        img = go.GetComponent<Image>();
        img.sprite = s; img.color = c; img.raycastTarget = false;
        var rt = (RectTransform)go.transform;
        rt.sizeDelta = size;
        return rt;
    }

    static Sprite MakeCircle(int n)
    {
        var tex = new Texture2D(n, n, TextureFormat.RGBA32, false);
        float r = n * 0.5f;
        for (int y = 0; y < n; y++)
            for (int x = 0; x < n; x++)
            {
                float d = Vector2.Distance(new Vector2(x + 0.5f, y + 0.5f), new Vector2(r, r));
                float a = Mathf.Clamp01(r - d);                     // 縁をなめらかに
                float ring = d > r - 6f ? 1f : 0.55f;               // 縁を少し濃く
                tex.SetPixel(x, y, new Color(1, 1, 1, a * ring));
            }
        tex.Apply();
        return Sprite.Create(tex, new Rect(0, 0, n, n), new Vector2(0.5f, 0.5f));
    }
}
