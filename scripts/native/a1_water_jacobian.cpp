// Offline candidate-only A1 initial-state derivative check. No time integration.
#include "System.h"
#include "Script.h"
#include <QCoreApplication>
#include <fstream>
#include <iostream>
#include <iomanip>
#include <stdexcept>

struct WaterJacobianTestAccess {
 static void run(System& s,const char* expected,const char* output,double step) {
  s.InitializeSolver(false);
  auto X=s.GetStateVariables("Storage",Expression::timing::present,false);
  const int n=X.size();
  auto baseline=s.GetResiduals("Storage",X,false);
  s.SolverSettings.water_jacobian_relative_step=step;
  s.SolverSettings.colored_water_jacobian=false;
  s.SolverSettings.full_water_jacobian=true;
  auto full=s.WaterJacobian("Storage",X);
  auto after=s.GetResiduals("Storage",X,false);
  double restore=0;
  for(int i=0;i<n;++i){
   restore=std::max(restore,std::abs(after[i]-baseline[i]));
   if(s.blocks[i].GetVal("Storage",Expression::timing::present)!=X[i])throw std::runtime_error("storage not restored");
  }
  if(restore>1e-14)throw std::runtime_error("residual not restored");
  std::ifstream in(expected);int size;in>>size;
  if(!in || size!=n)throw std::runtime_error("independent matrix size mismatch");
  int rigid_count=0;for(int i=0;i<n;++i)if(s.blocks[i].isrigid("Storage"))rigid_count++;
  double error=0,scale=0;
  for(int i=0;i<n;++i)for(int j=0;j<n;++j){
   double v;in>>v;if(!in)throw std::runtime_error("truncated independent matrix");
   if(i==j && !s.blocks[i].isrigid("Storage"))v+=1/s.dt();
   if(!std::isfinite(full(i,j)))throw std::runtime_error("nonfinite native matrix");
   error=std::max(error,std::abs(full(i,j)-v));scale=std::max(scale,std::abs(v));
  }
  double storageerror=0;
  for(int i=0;i<n;++i){double v;in>>v;if(!in)throw std::runtime_error("missing initial storage reference");storageerror=std::max(storageerror,std::abs(X[i]-v));}
  if(storageerror>1e-12)throw std::runtime_error("initial storage mismatch");
  std::vector<double> expected_heads(n,10.);double first_head;
  if(in>>first_head){expected_heads[0]=first_head;for(int i=1;i<n;++i)if(!(in>>expected_heads[i]))throw std::runtime_error("truncated initial head reference");}
  else if(!in.eof())throw std::runtime_error("invalid initial head reference");
  double headerror=0;
  for(int i=0;i<n;++i)headerror=std::max(headerror,std::abs(s.blocks[i].GetVal("head",Expression::timing::present)-expected_heads[i]));
  if(headerror>1e-8)throw std::runtime_error("initial head mismatch");
  std::ofstream out(output);out<<std::setprecision(17)<<n<<" "<<s.dt()<<"\n";
  for(int i=0;i<n;++i){for(int j=0;j<n;++j)out<<full(i,j)<<" ";out<<"\n";}
  out.close();
  s.SolverSettings.full_water_jacobian=false;
  auto endpoint=s.WaterJacobian("Storage",X);
  std::ofstream ep(std::string(output)+".endpoint");ep<<std::setprecision(17)<<n<<" "<<s.dt()<<"\n";
  for(int i=0;i<n;++i){for(int j=0;j<n;++j)ep<<endpoint(i,j)<<" ";ep<<"\n";}
  s.GetResiduals("Storage",X,false);
  std::cout<<std::setprecision(17)<<"RESULT {\"unknowns\":"<<n<<",\"rigid_unknowns\":"<<rigid_count<<",\"dt_day\":"<<s.dt()<<",\"relative_step\":"<<step
    <<",\"full_matrix_max_error\":"<<error<<",\"expected_matrix_max_scale\":"<<scale
    <<",\"relative_matrix_error\":"<<error/scale<<",\"residual_restore_error\":"<<restore
    <<",\"initial_storage_error_m3\":"<<storageerror<<",\"initial_head_error_m\":"<<headerror<<",\"passed\":"<<((error<=2e-7*scale)?"true":"false")<<"}\n";
  if(error>2e-7*scale)throw std::runtime_error("independent matrix mismatch");
 }
};
int main(int argc,char** argv){
 QCoreApplication app(argc,argv);if(argc!=7)return 2;
 try{System s;s.SetSilent(true);s.SetDefaultTemplatePath(argv[1]);s.SetWorkingFolder(argv[2]);Script script(argv[3],&s);
 if(!s.CreateFromScript(script,std::string(argv[1])+"settings.json"))return 3;
 WaterJacobianTestAccess::run(s,argv[4],argv[5],std::stod(argv[6]));
 }catch(const std::exception& e){std::cerr<<e.what()<<"\n";return 1;}
}
