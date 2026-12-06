interface OrdoLogoProps {
  size?: number;
  className?: string;
}

export function OrdoLogo({ size = 28, className = "" }: OrdoLogoProps) {
  return (
    <img
      src="/ordo-icon.png"
      alt=""
      aria-hidden="true"
      width={size}
      height={size}
      className={`shrink-0 select-none object-contain ${className}`}
      style={{ width: size, height: size }}
    />
  );
}
