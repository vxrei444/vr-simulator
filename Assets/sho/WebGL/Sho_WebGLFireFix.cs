using UnityEngine;
using UnityEngine.SceneManagement;

/// <summary>
/// WebGL 版で炎がピンクの四角になるのを直す（WebGL 版のローカル用。GitHub には上げない）。
/// 原因: 炎のプレハブ（LargeFlames）が参照しているマテリアルがリポジトリに入っておらず、
///       マテリアル無し＝ピンク表示になっている。他の人のフォルダは触らず、実行時にだけ差し替える。
/// シーンを読み込むたびに、マテリアルが無い／使えないパーティクルを探して、
/// URP の Particles/Unlit で作った炎（加算・白→オレンジ→赤）／火の粉／煙のマテリアルを付ける。
/// 火の粉は建物に当たると消えるようにして、上の階まで上がらないようにする。
/// </summary>
public static class Sho_WebGLFireFix
{
    static Material fireMat, smokeMat;

    [RuntimeInitializeOnLoadMethod(RuntimeInitializeLoadType.AfterSceneLoad)]
    static void Boot()
    {
        bool run = Application.platform == RuntimePlatform.WebGLPlayer;
#if UNITY_EDITOR
        run |= UnityEditor.EditorPrefs.GetBool("Sho_MobileTouchTest", false);
#endif
        if (!run) return;
        SceneManager.sceneLoaded += (_, __) => Fix();
        Fix();
    }

    static bool IsBroken(Material m)
    {
        if (m == null || m.shader == null) return true;
        if (!m.shader.isSupported) return true;
        return m.shader.name == "Hidden/InternalErrorShader";
    }

    static void Fix()
    {
        int n = 0;
        foreach (var r in Object.FindObjectsByType<ParticleSystemRenderer>(FindObjectsInactive.Include, FindObjectsSortMode.None))
        {
            var mats = r.sharedMaterials;
            if (mats.Length == 0) mats = new Material[1];
            bool changed = false;
            var kind = KindOf(r);
            for (int i = 0; i < mats.Length; i++)
            {
                if (!IsBroken(mats[i])) continue;
                mats[i] = kind == Kind.Smoke ? SmokeMat() : kind == Kind.Ember ? EmberMat() : FireMat();
                changed = true;
            }
            if (changed)
            {
                r.sharedMaterials = mats;
                var ps = r.GetComponent<ParticleSystem>();
                if (ps != null) Tune(ps, kind);
                n++;
            }
        }
        if (n > 0) Debug.Log($"[Sho_WebGLFireFix] マテリアルの無いパーティクル {n} 個を差し替えました");
    }

    enum Kind { Fire, Ember, Smoke }

    static Kind KindOf(Component c)
    {
        string s = c.gameObject.name.ToLowerInvariant();
        if (s.Contains("smoke") || s.Contains("煙")) return Kind.Smoke;
        if (s.Contains("ember") || s.Contains("spark") || s.Contains("火の粉")) return Kind.Ember;
        return Kind.Fire;
    }

    // 色の変化と動きを、簡易的な炎らしく整える
    static void Tune(ParticleSystem ps, Kind kind)
    {
        var main = ps.main;
        main.startColor = Color.white;                       // 色は下の「寿命に合わせた色」で決める
        var uv = ps.textureSheetAnimation; uv.enabled = false; // 元の連番画像用の設定は外す（1枚絵なので）
        var col = ps.colorOverLifetime;
        col.enabled = true;
        var g = new Gradient();
        if (kind == Kind.Ember)
        {
            // 火の粉：白っぽい黄 → オレンジ → 赤で消える
            g.SetKeys(
                new[] { new GradientColorKey(new Color(1f, 0.95f, 0.75f), 0f), new GradientColorKey(new Color(1f, 0.55f, 0.1f), 0.4f), new GradientColorKey(new Color(0.85f, 0.15f, 0.05f), 1f) },
                new[] { new GradientAlphaKey(1f, 0f), new GradientAlphaKey(0.9f, 0.6f), new GradientAlphaKey(0f, 1f) });
            // 天井（建物の当たり判定）に当たったら消す → 上の階まで上がらない
            var c = ps.collision;
            c.enabled = true;
            c.type = ParticleSystemCollisionType.World;
            c.mode = ParticleSystemCollisionMode.Collision3D;
            c.lifetimeLoss = 1f;
            c.quality = ParticleSystemCollisionQuality.Low;
            c.radiusScale = 0.5f;
            // 念のため寿命も短めに（元は2〜3秒）
            main.startLifetime = new ParticleSystem.MinMaxCurve(0.8f, 1.6f);
        }
        else if (kind == Kind.Fire)
        {
            // 炎：根元は白っぽい黄 → オレンジ → 赤 → 透明
            g.SetKeys(
                new[] { new GradientColorKey(new Color(1f, 0.93f, 0.7f), 0f), new GradientColorKey(new Color(1f, 0.6f, 0.15f), 0.25f), new GradientColorKey(new Color(0.95f, 0.25f, 0.05f), 0.6f), new GradientColorKey(new Color(0.5f, 0.08f, 0.02f), 1f) },
                new[] { new GradientAlphaKey(0f, 0f), new GradientAlphaKey(0.9f, 0.1f), new GradientAlphaKey(0.6f, 0.6f), new GradientAlphaKey(0f, 1f) });
            var sz = ps.sizeOverLifetime;   // 上に行くほど細く
            sz.enabled = true;
            sz.size = new ParticleSystem.MinMaxCurve(1f, new AnimationCurve(new Keyframe(0f, 0.7f), new Keyframe(0.3f, 1f), new Keyframe(1f, 0.35f)));
        }
        else
        {
            g.SetKeys(
                new[] { new GradientColorKey(new Color(0.25f, 0.23f, 0.22f), 0f), new GradientColorKey(new Color(0.15f, 0.14f, 0.14f), 1f) },
                new[] { new GradientAlphaKey(0f, 0f), new GradientAlphaKey(0.5f, 0.2f), new GradientAlphaKey(0f, 1f) });
        }
        col.color = new ParticleSystem.MinMaxGradient(g);
    }

    static Material emberMat;

    static Material FireMat()
    {
        if (fireMat != null) return fireMat;
        fireMat = Make("Sho_WebGLFire", Color.white, additive: true, FlameTex(128));
        return fireMat;
    }

    static Material EmberMat()
    {
        if (emberMat != null) return emberMat;
        emberMat = Make("Sho_WebGLEmber", Color.white, additive: true, SoftDot(32));
        return emberMat;
    }

    static Material SmokeMat()
    {
        if (smokeMat != null) return smokeMat;
        smokeMat = Make("Sho_WebGLSmoke", Color.white, additive: false, SoftDot(64));
        return smokeMat;
    }

    static Material Make(string name, Color color, bool additive, Texture2D tex)
    {
        var sh = Shader.Find("Universal Render Pipeline/Particles/Unlit");
        if (sh == null) sh = Shader.Find("Sprites/Default");
        var m = new Material(sh) { name = name };
        if (m.HasProperty("_BaseMap")) m.SetTexture("_BaseMap", tex);
        if (m.HasProperty("_MainTex")) m.SetTexture("_MainTex", tex);
        if (m.HasProperty("_BaseColor")) m.SetColor("_BaseColor", color);
        m.color = color;
        if (sh.name.StartsWith("Universal"))
        {
            // 透明にして、炎は加算・煙は普通の半透明で重ねる
            m.SetFloat("_Surface", 1f);
            m.SetFloat("_Blend", additive ? 2f : 0f);
            m.SetFloat("_SrcBlend", (float)UnityEngine.Rendering.BlendMode.SrcAlpha);
            m.SetFloat("_DstBlend", (float)(additive ? UnityEngine.Rendering.BlendMode.One : UnityEngine.Rendering.BlendMode.OneMinusSrcAlpha));
            m.SetFloat("_ZWrite", 0f);
            m.EnableKeyword("_SURFACE_TYPE_TRANSPARENT");
            m.renderQueue = (int)UnityEngine.Rendering.RenderQueue.Transparent;
        }
        return m;
    }

    // 炎の1枚絵：下がふくらみ上がすぼまる、しずく形。中心ほど明るい
    static Texture2D FlameTex(int n)
    {
        var t = new Texture2D(n, n, TextureFormat.RGBA32, false) { wrapMode = TextureWrapMode.Clamp };
        for (int y = 0; y < n; y++)
            for (int x = 0; x < n; x++)
            {
                float u = (x + 0.5f) / n * 2f - 1f;        // -1..1（横）
                float v = (y + 0.5f) / n;                  // 0（下）..1（上）
                float halfW = Mathf.Lerp(0.75f, 0.08f, Mathf.Pow(v, 0.8f)) * Mathf.Sqrt(Mathf.Clamp01(v * 6f)); // 下が太く上が細い
                float a = halfW <= 0f ? 0f : Mathf.Clamp01(1f - Mathf.Abs(u) / halfW);
                a *= Mathf.Clamp01((1f - v) * 1.6f);       // 上に行くほど薄く
                a = a * a * (3f - 2f * a);
                t.SetPixel(x, y, new Color(1f, 1f, 1f, a));
            }
        t.Apply();
        return t;
    }

    // ふちがぼやけた丸（火の粉・煙の粒の形）
    static Texture2D SoftDot(int n)
    {
        var t = new Texture2D(n, n, TextureFormat.RGBA32, false) { wrapMode = TextureWrapMode.Clamp };
        float r = n * 0.5f;
        for (int y = 0; y < n; y++)
            for (int x = 0; x < n; x++)
            {
                float d = Vector2.Distance(new Vector2(x + 0.5f, y + 0.5f), new Vector2(r, r)) / r;
                float a = Mathf.Clamp01(1f - d);
                a = a * a * (3f - 2f * a);
                t.SetPixel(x, y, new Color(1f, 1f, 1f, a));
            }
        t.Apply();
        return t;
    }
}
