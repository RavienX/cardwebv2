import Card from "./Card";
import S1Finder from "./S1Finder";
import S1Tools from "./S1Tools";

export default function S1Index() {
  return (
    <Card level="S1 Query" trail={{}} title="S1 QUERY + S2 FILTER" side={[]}>
      <div className="s1"><S1Finder /><S1Tools /></div>
    </Card>
  );
}
