export default function ZerosOrb({ size = 40 }: { size?: number }) {
  return (
    <span
      className="zeros-orb relative inline-block shrink-0 rounded-full"
      style={{
        width: size,
        height: size,
        background:
          "radial-gradient(circle at 31% 24%, #f5fafc 0%, #c5d8e3 15%, #819bad 38%, #385268 67%, #172a3c 84%, #a9c1d0 100%)",
        boxShadow:
          "0 0 34px rgba(139,177,198,0.18), inset 0 0 0 1px rgba(255,255,255,0.34), inset 0 -5px 12px rgba(4,12,22,0.34)",
      }}
      aria-hidden
    >
      <span
        className="zeros-orb-core absolute rounded-full"
        style={{
          inset: size * 0.29,
          background: "radial-gradient(circle at 35% 28%, #344b60 0%, #172a3d 58%, #0b1522 100%)",
          boxShadow: "inset 0 1px 2px rgba(255,255,255,0.24), 0 0 10px rgba(8,20,32,0.45)",
        }}
      />
      <span
        className="zeros-orb-highlight absolute rounded-full"
        style={{
          width: size * 0.14,
          height: size * 0.14,
          top: size * 0.14,
          left: size * 0.29,
          background: "rgba(255,255,255,0.92)",
          boxShadow: "0 0 12px rgba(255,255,255,0.62)",
        }}
      />
    </span>
  );
}
