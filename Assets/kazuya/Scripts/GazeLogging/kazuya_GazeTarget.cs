// 担当: kazuya | Unity MonoBehaviour コールバック名 (Start/LateUpdate/OnDisable等) は変更しない。
using UnityEngine;

/// <summary>
/// Put this on the tagged root GameObject for an evacuation arrow/sign.
/// Give each target a unique targetId and add a non-trigger collider.
/// </summary>
[DisallowMultipleComponent]
public class kazuya_GazeTarget : MonoBehaviour
{
    [Tooltip("Unique ID within the experiment, e.g. B_FloorArrow_01")]
    public string targetId = "Arrow_01";

    [Tooltip("Optional aim point near the visible centre of the sign")]
    public Transform focusPoint;

    [Tooltip("Collider on this object or a child; trigger colliders are supported")]
    public Collider targetCollider;

    private void Reset()
    {
        targetCollider = GetComponent<Collider>();
        if (targetCollider == null)
            targetCollider = GetComponentInChildren<Collider>();
    }

    public Vector3 GetAimPoint()
    {
        if (focusPoint != null) return focusPoint.position;
        if (targetCollider != null) return targetCollider.bounds.center;
        Collider fallback = GetComponentInChildren<Collider>();
        return fallback != null ? fallback.bounds.center : transform.position;
    }
}
