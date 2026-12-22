import bgImage from "../assets/images/a2.jpg";

const Background = ({ contained = false }: { contained?: boolean }) => {
  return (
    <div
      aria-hidden="true"
      className={`${contained ? "absolute" : "fixed"} pointer-events-none inset-0 bg-cover bg-center bg-no-repeat`}
      style={{
        backgroundImage: `url(${bgImage})`,
        filter: contained ? "brightness(0.7)" : "brightness(0.4)",
        zIndex: 0,
      }}
    >
      <div className={`absolute inset-0 bg-black ${contained ? "opacity-40" : "opacity-60"}`}></div>
    </div>
  );
};

export default Background;
