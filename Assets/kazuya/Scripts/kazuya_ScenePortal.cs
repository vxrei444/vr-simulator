using UnityEngine;
using UnityEngine.SceneManagement;

/// <summary>
/// VR review scene portal: loads an explicitly configured scene from the active Build Profile.
/// Place this on a GameObject with a trigger Collider (e.g., GotoA/GotoB/GotoC).
/// </summary>
public sealed class kazuya_ScenePortal : MonoBehaviour
{
    [Header("遷移先 (Assets/.../SceneName.unity)")]
    [SerializeField] private string targetScenePath = "";

    [Header("入場判定")]
    [SerializeField] private string playerTag = "Player";

    private bool isLoading;

    private void Awake()
    {
        Collider zone = GetComponent<Collider>();
        if (zone == null || !zone.isTrigger)
        {
            Debug.LogWarning($"[kazuya_ScenePortal] {name}: Is Trigger が有効な Collider が必要です。", this);
        }
    }

    private void OnTriggerEnter(Collider other)
    {
        if (isLoading || !other.CompareTag(playerTag)) return;

        if (string.IsNullOrWhiteSpace(targetScenePath))
        {
            Debug.LogError($"[kazuya_ScenePortal] {name}: Target Scene Path が未設定です。", this);
            return;
        }

        int buildIndex = SceneUtility.GetBuildIndexByScenePath(targetScenePath);
        if (buildIndex < 0)
        {
            Debug.LogError($"[kazuya_ScenePortal] {name}: SceneがBuild Profilesに登録・有効化されていません: {targetScenePath}", this);
            return;
        }

        isLoading = true;
        Debug.Log($"[kazuya_ScenePortal] {name} -> {targetScenePath} (Build Index={buildIndex})");
        SceneManager.LoadScene(buildIndex, LoadSceneMode.Single);
    }
}
